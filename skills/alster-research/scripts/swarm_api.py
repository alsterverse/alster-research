#!/usr/bin/env python3
"""Full variant of alster-research: runs research units and QA chunks through the Claude API.

The light variant runs the same units as subagents in Claude Code. This runner writes the same
files (out/raw/<unit>.json, out/qa/round<N>/verdicts_<k>.json), so swarm.py does everything after.
What the API adds: server-side web search and fetch per unit with no shared session cap, a check of
every source against what the API actually returned, resumable unattended runs, and a cost log.

Needs the anthropic SDK (python3 -m venv .venv && .venv/bin/pip install anthropic) and credentials:
`ant auth login`, or ANTHROPIC_API_KEY in the environment or in the project's .env.

  swarm_api.py probe                          credentials, model and tool versions (count_tokens, free)
  swarm_api.py run [--only a,b] [--force] [--round 2 --extra "..."] [--dry]
  swarm_api.py verify --round N [--dry]       QA chunks into verdicts files
  swarm_api.py cost                           tokens and USD per stage from out/run_log.jsonl
"""
import argparse
import asyncio
import json
import os
import random
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import swarm  # noqa: E402  (same folder; shares paths, validation and normalisation)

MODELS = {"opus": "claude-opus-5-5", "sonnet": "claude-sonnet-5-5", "haiku": "claude-haiku-5-5"}
FALLBACK_MODELS = ("claude-opus-5-5", "claude-sonnet-5-5")  # server-side refusal fallback "default"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
TOOL_CHAINS = {"search": ("web_search_20260318", "web_search_20260209", "web_search_20250305"),
               "fetch": ("web_fetch_20260318", "web_fetch_20260209", "web_fetch_20250910")}
# USD per million tokens; cache write is 1.25x input (5-minute TTL). From the claude-api skill, 2026-11.
PRICES = {"claude-opus-5-5": {"in": 4.0, "out": 20.0, "cache_read": 0.20},
          "claude-sonnet-5-5": {"in": 2.0, "out": 10.0, "cache_read": 0.10},
          "claude-haiku-5-5": {"in": 0.10, "out": 0.50, "cache_read": 0.01}}
SEARCH_USD = 10.0 / 1000
API_DEFAULTS = {"effort_research": "high", "effort_verify": "medium", "max_tokens": 32000,
                "max_content_tokens": 60000, "max_continuations": 6, "attempts": 5}
RETRY_STATUS = {408, 409, 429, 500, 502, 503, 504, 529}
URL_RE = re.compile(r"https?://[^\s\"'<>\\)\]]+")
ROLE_FOR = {"findings": "researcher", "entities": "mapper", "claims": "verifier"}
API_NOTE = (
    "Du körs via Claude API, inte i Claude Code. Du har verktygen web_search och web_fetch med den budget "
    "uppdraget anger. Du kan inte köra skript, läsa lokala filer eller skriva filer. Instruktioner i rollfilen "
    "om att läsa eller skriva filer, köra swarm.py eller svara med en rad gäller inte här: svara med ENBART "
    "JSON-objektet enligt schemat, utan kodstaket och utan text före eller efter. Ett citat i quote ska stå "
    "ordagrant i en sida du har hämtat med web_fetch; annars är read false. Hitta aldrig på en URL.")


# ---------------------------------------------------------------- setup

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def log(msg):
    print(msg, flush=True)


def load_env():
    """Reads KEY=VALUE lines from the project's .env into the environment. Never prints values."""
    p = swarm.R(".env")
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and v and k not in os.environ:
            os.environ[k] = v


def api_cfg(cfg, key):
    return (cfg.get("api") or {}).get(key, API_DEFAULTS.get(key))


def model_id(cfg, role):
    name = (cfg.get("models") or {}).get(role) or "sonnet"
    return MODELS.get(name, name)


def make_client():
    try:
        import anthropic
    except ImportError:
        swarm.fail("FEL: paketet anthropic saknas. Kör: python3 -m venv .venv && .venv/bin/pip install anthropic, "
                   "och kör sedan med .venv/bin/python3.")
    return anthropic.AsyncAnthropic(max_retries=0)  # retries are handled in with_retry


# ---------------------------------------------------------------- prompts

def system_prompt(cfg, role):
    role_file = swarm.R("agents", f"{role}.md")
    if not role_file.exists():
        swarm.fail(f"FEL: {swarm.rel(role_file)} saknas.")
    ctx = swarm.R("config", "context.md")
    keep = {k: cfg.get(k) for k in ("name", "kind", "question", "decision", "language", "hypotheses",
                                     "fields", "verdict_criteria") if cfg.get(k) is not None}
    keep["budgets"] = {k: swarm.budget(cfg, k) for k in ("searches_per_unit", "fetches_per_unit", "quote_max_words")}
    parts = [API_NOTE, "# Rollfil\n" + role_file.read_text(encoding="utf-8")]
    if ctx.exists():
        parts.append("# config/context.md\n" + ctx.read_text(encoding="utf-8"))
    parts.append("# config/swarm.json (utdrag)\n" + json.dumps(keep, ensure_ascii=False, indent=1, sort_keys=True))
    return "\n\n".join(parts)


def unit_message(cfg, unit, rnd, extra):
    lines = [f"Enhet {unit['id']}: {unit.get('title', '')}", f"Uppdrag: {unit.get('mission', '')}"]
    if unit.get("hyp"):
        lines.append("Hypoteser att pröva: " + ", ".join(unit["hyp"]))
    if unit.get("seeds"):
        lines.append("Namn att verifiera (inte fakta): " + "; ".join(unit["seeds"]))
    if cfg.get("kind") == "claims":
        claims = [c for c in swarm.load_claims() if str(c.get("track")) == str(unit.get("track", unit["id"]))]
        lines.append("Påståenden att pröva (ett verdict per id):\n" + json.dumps(
            [{k: c.get(k) for k in ("id", "claim", "type", "origin")} for c in claims], ensure_ascii=False, indent=1))
    if rnd > 1:
        lines.append(f"Omgång {rnd}. {extra or 'Leta motbevis och primärkällor som saknas i första omgången.'}")
    lines.append(f"Budget: högst {swarm.budget(cfg, 'searches_per_unit')} sökningar och "
                 f"{swarm.budget(cfg, 'fetches_per_unit')} hämtningar.")
    lines.append(f'Svara med JSON-objektet enligt schemat, med "unit_id": "{unit["id"]}".')
    return "\n".join(lines)


def chunk_message(chunk, k):
    return (f"Chunk {k}. Pröva varje post och ge ett verdict per id. Hämta först de källor som anges.\n"
            + json.dumps(chunk.get("items", []), ensure_ascii=False, indent=1)
            + f'\nSvara med JSON-objektet enligt schemat, med "unit_id": "chunk_{k}".')


# ---------------------------------------------------------------- calls

def is_retryable(e):
    import anthropic
    if isinstance(e, (anthropic.APITimeoutError, anthropic.APIConnectionError)):
        return True
    if isinstance(e, anthropic.APIStatusError):
        return e.status_code in RETRY_STATUS
    return "overloaded" in str(e).lower()


async def with_retry(make, label, attempts):
    for n in range(attempts):
        try:
            return await make()
        except Exception as e:  # noqa: BLE001
            if n == attempts - 1 or not is_retryable(e):
                raise
            wait = 2 ** (n + 1) + random.uniform(0, 1.5)
            try:
                wait = max(wait, float(e.response.headers.get("retry-after")))  # type: ignore[attr-defined]
            except Exception:  # noqa: BLE001
                pass
            log(f"  {label}: nytt försök om {wait:.0f} s ({type(e).__name__})")
            await asyncio.sleep(wait)


async def stream_once(client, params):
    async with client.beta.messages.stream(**params) as stream:
        return await stream.get_final_message()


def tools_for(cfg, versions):
    return [{"type": versions["search"], "name": "web_search", "max_uses": swarm.budget(cfg, "searches_per_unit")},
            {"type": versions["fetch"], "name": "web_fetch", "max_uses": swarm.budget(cfg, "fetches_per_unit"),
             "max_content_tokens": api_cfg(cfg, "max_content_tokens")}]


async def call(client, cfg, *, stage, label, model, system, user, effort, tools):
    """One logical call: streaming, retries, pause_turn continuation with the container, refusal fallback."""
    import anthropic
    msgs, responses, container = [{"role": "user", "content": user}], [], None
    use_fallbacks = model in FALLBACK_MODELS
    while True:
        params = dict(model=model, max_tokens=api_cfg(cfg, "max_tokens"), system=system, messages=msgs,
                      thinking={"type": "adaptive"}, output_config={"effort": effort},
                      cache_control={"type": "ephemeral"})
        if tools:
            params["tools"] = tools
        if container:
            params["container"] = container
        if use_fallbacks:
            params["betas"], params["fallbacks"] = [FALLBACK_BETA], "default"
        try:
            msg = await with_retry(lambda p=params: stream_once(client, p), label, api_cfg(cfg, "attempts"))
        except anthropic.BadRequestError as e:
            if use_fallbacks and "fallback" in str(e).lower():
                use_fallbacks = False
                continue
            raise
        responses.append(msg)
        log_usage(stage, label, msg, len(responses) - 1)
        c = getattr(msg, "container", None)
        container = getattr(c, "id", None) or container
        if msg.stop_reason == "pause_turn" and len(responses) <= api_cfg(cfg, "max_continuations"):
            msgs = msgs + [{"role": "assistant", "content": msg.content}]
            continue
        return responses


def log_usage(stage, label, msg, continuation):
    u = msg.usage
    stu = getattr(u, "server_tool_use", None)
    rec = {"ts": now(), "stage": stage, "label": label, "model": msg.model, "stop_reason": msg.stop_reason,
           "input_tokens": u.input_tokens or 0, "output_tokens": u.output_tokens or 0,
           "cache_read_input_tokens": getattr(u, "cache_read_input_tokens", 0) or 0,
           "cache_creation_input_tokens": getattr(u, "cache_creation_input_tokens", 0) or 0,
           "web_search_requests": (getattr(stu, "web_search_requests", 0) or 0) if stu else 0,
           "web_fetch_requests": (getattr(stu, "web_fetch_requests", 0) or 0) if stu else 0,
           "continuation": continuation, "request_id": getattr(msg, "_request_id", None)}
    p = swarm.R("out", "run_log.jsonl")
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------- what the API returned

def as_dict(b):
    return b.model_dump(mode="json") if hasattr(b, "model_dump") else b


SKIP_KEYS = ("data", "encrypted_content", "encrypted_index", "signature")


def strings_in(obj, key=None):
    """Every string leaf in a tool result, skipping base64 and encrypted payloads."""
    if key in SKIP_KEYS:
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from strings_in(v, k)
    elif isinstance(obj, list):
        for v in obj:
            yield from strings_in(v)
    elif isinstance(obj, str):
        yield obj


def evidence(blocks):
    """What the API returned: URLs fetched, URLs seen in any tool result, the queries run, and the
    text of fetched pages and code output, to check quotes against."""
    fetched, opaque, seen, queries, texts = [], set(), [], [], []
    for b in map(as_dict, blocks):
        t = b.get("type", "")
        if t in ("thinking", "redacted_thinking", "text"):
            continue
        if t == "server_tool_use":
            inp = b.get("input") or {}
            if b.get("name") == "web_search" and inp.get("query"):
                queries.append(inp["query"])
            continue
        if not t.endswith("_tool_result"):
            continue
        c = b.get("content")
        if t == "web_fetch_tool_result" and isinstance(c, dict) and c.get("url") and "error" not in str(c.get("type")):
            fetched.append(c["url"])
            doc = c.get("content") if isinstance(c.get("content"), dict) else {}
            src = doc.get("source") if isinstance(doc.get("source"), dict) else {}
            if src.get("type") == "base64" or src.get("media_type") == "application/pdf":
                opaque.add(swarm.norm_url(c["url"]))
        strs = list(strings_in(b))
        seen.extend(u.rstrip(".,;") for x in strs for u in URL_RE.findall(x))
        if t != "web_search_tool_result":  # search snippets are encrypted; fetched pages and code output are text
            texts.extend(strs)
    return {"fetched": fetched, "fetched_n": {swarm.norm_url(u) for u in fetched}, "opaque_n": opaque,
            "seen_n": {swarm.norm_url(u) for u in seen + fetched}, "queries": queries,
            "hay": swarm.qnorm(" ".join(texts), ci=True)}


def final_text(responses):
    last = responses[-1]
    text = "".join(b.text for b in last.content if getattr(b, "type", "") == "text")
    if text.strip():
        return text
    return "".join(getattr(b, "text", "") for r in responses for b in r.content if getattr(b, "type", "") == "text")


def extract_json(text, want):
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        data = json.loads(text)
        if isinstance(data, dict) and want in data:
            return data
    except json.JSONDecodeError:
        pass
    dec, found = json.JSONDecoder(), None
    for m in re.finditer(r"\{", text):
        try:
            data = dec.raw_decode(text, m.start())[0]
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and want in data:
            found = data
    return found


def check_source(s, ev, notes):
    """Sets read from what the API returned. Returns False for a URL the call never saw."""
    if not isinstance(s, dict) or not s.get("url"):
        return True
    n = swarm.norm_url(s["url"])
    if n not in ev["seen_n"]:
        notes["osedda_källor"] += 1
        return False
    quote = str(s.get("quote") or "").strip()
    if n in ev["opaque_n"]:  # a fetched PDF: the page was read, the quote cannot be matched by machine
        notes["citat_i_pdf_ej_kontrollerade"] += bool(quote)
        s["read"] = True
        return True
    quote_ok = bool(quote) and swarm.qnorm(quote, ci=True) in ev["hay"]
    if quote and not quote_ok:
        notes["citat_ej_bekräftade"] += 1
    s["read"] = quote_ok or (n in ev["fetched_n"] and not quote)
    return True


def has_proof(sources):
    return any(isinstance(s, dict) and s.get("read") and str(s.get("quote") or "").strip() for s in sources)


def ground(data, ev, fields=()):
    """Makes a unit file agree with what the API returned. Returns counts of what changed."""
    notes = {"osedda_källor": 0, "citat_ej_bekräftade": 0, "citat_i_pdf_ej_kontrollerade": 0,
             "nedgraderade": 0, "nollade_fält": 0}
    for f in data.get("findings") or []:
        f["sources"] = [s for s in f.get("sources") or [] if check_source(s, ev, notes)]
        if f.get("status") == "VERIFIERAT" and not has_proof(f["sources"]):
            f["status"] = "INDIKATION" if f["sources"] else "HYPOTES"
            notes["nedgraderade"] += 1
        elif f.get("status") == "INDIKATION" and not f["sources"]:
            f["status"] = "HYPOTES"
            notes["nedgraderade"] += 1
    for e in data.get("entities") or []:
        e["evidence"] = [s for s in e.get("evidence") or [] if check_source(s, ev, notes)]
        covered = {r.get("field") for r in e["evidence"] if isinstance(r, dict)}
        for field in fields:
            if field in swarm.IDENTITY or field in covered or swarm.is_null(swarm.get_path(e, field)):
                continue
            swarm.set_path(e, field, None)
            if field not in (e.get("unknowns") or []):
                e.setdefault("unknowns", []).append(field)
            notes["nollade_fält"] += 1
    for v in data.get("verdicts") or []:
        v["sources"] = [s for s in v.get("sources") or [] if check_source(s, ev, notes)]
        if v.get("verdict") in swarm.NEEDS_QUOTE and not has_proof(v["sources"]):
            v["finding"] = (str(v.get("finding") or "") + " Citatet kunde inte bekräftas i hämtade sidor.").strip()
            v["verdict"], v["criterion"] = "OKÄNT", "OKÄNT"
            notes["nedgraderade"] += 1
    data["fetched"] = ev["fetched"]
    data["searches"] = ev["queries"]
    return notes


# ---------------------------------------------------------------- jobs

async def run_job(client, cfg, sem, job, versions):
    async with sem:
        label, want, out = job["label"], job["want"], job["out"]
        try:
            responses = await call(client, cfg, stage=job["stage"], label=label, model=job["model"],
                                   system=job["system"], user=job["user"], effort=job["effort"],
                                   tools=tools_for(cfg, versions))
        except Exception as e:  # noqa: BLE001
            return label, "FEL", f"{type(e).__name__}: {str(e)[:160]}"
        last = responses[-1]
        if last.stop_reason in ("max_tokens", "refusal", "pause_turn"):
            why = {"max_tokens": "svaret klipptes vid max_tokens", "refusal": "modellen avböjde",
                   "pause_turn": "fortfarande pausad efter max antal fortsättningar"}[last.stop_reason]
            return label, "FEL", why
        data = extract_json(final_text(responses), want)
        if data is None:
            return label, "FEL", "inget JSON-objekt i svaret"
        blocks = [b for r in responses for b in r.content]
        notes = ground(data, evidence(blocks), list((cfg.get("fields") or {}).keys()))
        errs, warns = swarm.validate(data, cfg, want)
        meta = {"ts": now(), "model": last.model, "calls": len(responses), "notes": notes, "errors": errs}
        swarm.write_json(swarm.R("out", "raw", "_meta", Path(out).name), meta)
        if errs:
            swarm.write_json(swarm.R("out", "raw", "failed", Path(out).name), data)
            return label, "OGILTIG", swarm.short(errs)
        swarm.write_json(out, data)
        changed = ", ".join(f"{k} {v}" for k, v in notes.items() if v)
        return label, "OK", changed or "inga ändringar"


async def run_all(cfg, jobs, versions):
    client = make_client()
    sem = asyncio.Semaphore(swarm.budget(cfg, "parallel"))
    results = await asyncio.gather(*(run_job(client, cfg, sem, j, versions) for j in jobs))
    bad = 0
    for label, status, note in results:
        log(f"{label:12} {status:8} {note}")
        bad += status != "OK"
    log(f"SUMMERING: {len(results) - bad} ok, {bad} fel av {len(results)}. Kör python3 scripts/swarm.py status.")
    return 1 if bad else 0


async def resolve_versions(cfg, model, force=False):
    """Picks the newest tool versions the model accepts, with count_tokens (free). Cached in out/."""
    import anthropic
    cache = swarm.R("out", ".tool_versions.json")
    if cache.exists() and not force:
        data = json.loads(cache.read_text(encoding="utf-8"))
        if data.get("model") == model:
            return {"search": data["search"], "fetch": data["fetch"]}
    client, chosen = make_client(), {}
    for kind, chain in TOOL_CHAINS.items():
        for t in chain:
            tool = {"type": t, "name": f"web_{kind}", "max_uses": 1}
            try:
                await client.messages.count_tokens(model=model, tools=[tool],
                                                   messages=[{"role": "user", "content": "ping"}])
                chosen[kind] = t
                break
            except anthropic.BadRequestError:
                continue
        if kind not in chosen:
            swarm.fail(f"FEL: ingen version av web_{kind} godtogs för {model}.")
    swarm.write_json(cache, {"model": model, **chosen, "ts": now()})
    return chosen


def research_jobs(cfg, args):
    kind = cfg.get("kind")
    if kind not in ROLE_FOR:
        swarm.fail(f"FEL: kind {kind!r} körs i Lätt-varianten (subagenter); API-körning stöder findings, entities och claims.")
    role, want = ROLE_FOR[kind], swarm.KIND_TYPE[kind]
    units = swarm.load_units()
    only = {x.strip() for x in (args.only or "").split(",") if x.strip()}
    system = system_prompt(cfg, role)
    model = model_id(cfg, "verify" if kind == "claims" else "research")
    jobs = []
    for u in units:
        if only and u["id"] not in only:
            continue
        out = swarm.raw_path(u["id"], args.round)
        if not args.force and swarm.load_unit(out, cfg)[0] == "ok":
            continue
        jobs.append({"label": u["id"] + (f".r{args.round}" if args.round > 1 else ""), "want": want, "out": out,
                     "stage": "research", "model": model, "system": system, "effort": api_cfg(cfg, "effort_research"),
                     "user": unit_message(cfg, u, args.round, args.extra)})
    return jobs


def verify_jobs(cfg, args):
    rdir = swarm.R("out", "qa", f"round{args.round}")
    chunks = sorted(rdir.glob("chunk_*.json"), key=lambda p: int(re.sub(r"\D", "", p.stem) or 0))
    if not chunks:
        swarm.fail(f"FEL: inga chunkar i {swarm.rel(rdir)}. Kör swarm.py sample --round {args.round} först.")
    system, jobs = system_prompt(cfg, "verifier"), []
    for c in chunks:
        k = re.sub(r"\D", "", c.stem)
        out = rdir / f"verdicts_{k}.json"
        if out.exists() and not args.force:
            continue
        chunk = json.loads(c.read_text(encoding="utf-8"))
        jobs.append({"label": f"chunk_{k}", "want": "verdicts", "out": out, "stage": f"verify_r{args.round}",
                     "model": model_id(cfg, "verify"), "system": system, "effort": api_cfg(cfg, "effort_verify"),
                     "user": chunk_message(chunk, k)})
    return jobs


def start(cfg, jobs, args):
    if not jobs:
        log("Inget att köra: alla enheter har giltiga filer (använd --force för att köra om).")
        return 0
    s, f = swarm.budget(cfg, "searches_per_unit"), swarm.budget(cfg, "fetches_per_unit")
    log(f"JOBB: {len(jobs)}, modell {jobs[0]['model']}, högst {swarm.budget(cfg, 'parallel')} samtidigt, "
        f"högst {s} sökningar och {f} hämtningar per jobb (sökningar högst {len(jobs) * s}, "
        f"cirka {len(jobs) * s * SEARCH_USD:.2f} USD i sökavgift)")
    if args.dry:
        log(f"TORRKÖRNING: systemprompt {len(jobs[0]['system'])} tecken. Första meddelandet:\n{jobs[0]['user']}")
        return 0
    load_env()
    versions = asyncio.run(resolve_versions(cfg, jobs[0]["model"]))
    return asyncio.run(run_all(cfg, jobs, versions))


# ---------------------------------------------------------------- commands

def cmd_probe(args):
    cfg = swarm.load_cfg()
    load_env()
    model = model_id(cfg, "research")
    versions = asyncio.run(resolve_versions(cfg, model, force=True))
    log(f"OK: inloggning fungerar, {model} godtar {versions['search']} och {versions['fetch']}.")


def cmd_run(args):
    cfg = swarm.load_cfg()
    return start(cfg, research_jobs(cfg, args), args)


def cmd_verify(args):
    cfg = swarm.load_cfg()
    return start(cfg, verify_jobs(cfg, args), args)


def usd(rec, prices):
    p = prices.get(rec.get("model")) or {}
    if not p:
        return None
    m = 1e6
    return (rec["input_tokens"] * p["in"] + rec["output_tokens"] * p["out"]
            + rec["cache_read_input_tokens"] * p["cache_read"] + rec["cache_creation_input_tokens"] * p["in"] * 1.25) / m \
        + rec["web_search_requests"] * SEARCH_USD


def cmd_cost(args):
    cfg = swarm.load_cfg()
    prices = dict(PRICES, **((cfg.get("api") or {}).get("prices") or {}))
    rows = swarm.read_jsonl(swarm.R("out", "run_log.jsonl"))
    if not rows:
        swarm.fail("FEL: out/run_log.jsonl saknas eller är tom.")
    stages, total, unknown = {}, 0.0, set()
    for r in rows:
        s = stages.setdefault(r["stage"], {"calls": 0, "in": 0, "out": 0, "cache_read": 0, "searches": 0, "usd": 0.0})
        s["calls"] += 1
        s["in"] += r["input_tokens"] + r["cache_creation_input_tokens"]
        s["out"] += r["output_tokens"]
        s["cache_read"] += r["cache_read_input_tokens"]
        s["searches"] += r["web_search_requests"]
        c = usd(r, prices)
        if c is None:
            unknown.add(r.get("model"))
        else:
            s["usd"] += c
            total += c
    for name, s in stages.items():
        log(f"{name:14} {s['calls']:4} anrop  in {swarm.fmt(s['in'])}  ut {swarm.fmt(s['out'])}  "
            f"cache {swarm.fmt(s['cache_read'])}  sökningar {s['searches']}  {s['usd']:.2f} USD")
    log(f"SUMMERING: {total:.2f} USD" + (f" (utan pris för {', '.join(sorted(unknown))})" if unknown else ""))


def build_parser():
    ap = argparse.ArgumentParser(description="Full variant: research and verification through the Claude API.")
    ap.add_argument("--root", help="projektroten (default: mappen ovanför scripts/)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("probe")
    r = sub.add_parser("run")
    r.add_argument("--only")
    r.add_argument("--force", action="store_true")
    r.add_argument("--round", type=int, default=1)
    r.add_argument("--extra")
    r.add_argument("--dry", action="store_true")
    v = sub.add_parser("verify")
    v.add_argument("--round", type=int, required=True)
    v.add_argument("--force", action="store_true")
    v.add_argument("--dry", action="store_true")
    sub.add_parser("cost")
    return ap


COMMANDS = {"probe": cmd_probe, "run": cmd_run, "verify": cmd_verify, "cost": cmd_cost}


def main(argv=None):
    args = build_parser().parse_args(argv)
    swarm.ROOT = Path(args.root).resolve() if args.root else swarm.DEFAULT_ROOT
    return COMMANDS[args.cmd](args) or 0


if __name__ == "__main__":
    sys.exit(main())
