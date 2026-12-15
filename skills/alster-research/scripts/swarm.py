#!/usr/bin/env python3
"""swarm.py: the deterministic layer of a research swarm (alster-research skill).

One file, standard library only, Python 3.9+. Validates, merges, samples, scores and
checks the files described in references/contracts.md of the alster-research skill.

    python3 scripts/swarm.py [--root DIR] <command> [options]

Commands: init, units, check, status, mark, pending, merge, sample, verdicts, claims,
quotes, report, estimate, score. Output is short Swedish text for the orchestrator.
"""
import argparse
import csv
import io
import json
import math
import os
import random
import re
import shutil
import sys
import unicodedata
from collections import Counter, OrderedDict
from datetime import date
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

SCRIPT = Path(__file__).resolve()
DEFAULT_ROOT = SCRIPT.parent.parent
ROOT = DEFAULT_ROOT

KINDS = ("findings", "entities", "claims", "corpus")
KIND_TYPE = {"findings": "findings", "corpus": "findings", "entities": "entities", "claims": "verdicts"}
LABELS = {"findings": ("fynd", "VERIFIERAT"), "entities": ("entiteter", "evidensrader"),
          "verdicts": ("verdicts", "HÅLLER")}
TOP_KEYS = {
    "findings": ("unit_id", "summary", "findings", "counter_evidence", "premise_breaks", "questions",
                 "not_found", "searches", "fetched"),
    "entities": ("unit_id", "entities", "not_found", "searches", "fetched"),
    "verdicts": ("unit_id", "verdicts", "not_found", "searches", "fetched"),
}
ITEM_LABEL = {"findings": "fynd", "entities": "entitet", "verdicts": "verdict"}
FINDING_KEYS = ("claim", "detail", "status", "sources", "hypotheses", "implication")
STATUSES = ("VERIFIERAT", "INDIKATION", "HYPOTES")
WEIGHT = {"VERIFIERAT": 3, "INDIKATION": 2, "HYPOTES": 0}
EFFECTS = ("stödjer", "motsäger", "neutral")
VERDICTS = ("HÅLLER", "DELVIS", "HÅLLER_INTE", "OKÄNT", "EJ_LÄSBAR", "KRÄVER_MÄNNISKA")
NEEDS_QUOTE = ("HÅLLER", "DELVIS", "HÅLLER_INTE")
NOT_COUNTED = ("EJ_LÄSBAR", "KRÄVER_MÄNNISKA")
IDENTITY = ("name", "url", "aliases")
SCORE_OPS = ("true", "false", "eq", "in", "gte", "lte", "notnull")

BUDGET_DEFAULTS = {"searches_per_unit": 12, "fetches_per_unit": 10, "parallel": 8, "max_attempts": 2,
                   "min_findings": 6, "min_verified": 3, "search_cap": 200, "quote_max_words": 15}
QA_DEFAULTS = {"sample_pct": 15, "chunk_size": 25, "pass_rate": 0.8, "max_items": 40}

TRACKING = {"fbclid", "gclid", "dclid", "msclkid", "yclid", "ref", "ref_src", "mc_cid", "mc_eid", "_ga", "_gl",
            "igshid", "srsltid", "_hsenc", "_hsmi", "mkt_tok", "spm"}
GENERIC_HOSTS = {"facebook.com", "instagram.com", "linkedin.com", "google.com", "wikipedia.org", "github.com",
                 "youtube.com", "x.com", "twitter.com", "apps.apple.com", "play.google.com", "tiktok.com",
                 "medium.com", "crunchbase.com", "allabolag.se", "proff.se", "bolagsfakta.se", "pinterest.com",
                 "reddit.com", "trustpilot.com", "g2.com", "capterra.com"}
PLATFORM_HOSTS = {"github.io", "wixsite.com", "myshopify.com", "webflow.io", "squarespace.com", "blogspot.com",
                  "wordpress.com", "netlify.app", "vercel.app", "herokuapp.com", "pages.dev", "notion.site"}
SECOND_LEVEL = {"co", "com", "org", "net", "ac", "gov", "edu"}
LEGAL_SUFFIXES = {"ab", "publ", "ltd", "limited", "gmbh", "inc", "oy", "oyj", "as", "asa", "aps", "bv", "nv", "sa",
                  "sas", "sl", "srl", "ag", "llc", "plc", "corp", "group", "holding", "holdings"}
REF_PHRASES = ("som ovan", "samma lins som", "samma som enhet", "föregående enhet", "se enhet", "som i enhet")

DASH_RE = re.compile("[\u2013\u2014]")
EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27bf\u2b05-\u2b55\ufe0f]")
QUOTE_MAP = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'", "\u2032": "'", "\u00b4": "'", "`": "'",
    "\u2039": "'", "\u203a": "'", "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u201f": '"', "\u2033": '"',
    "\u00ab": '"', "\u00bb": '"'})
INVISIBLE_RE = re.compile("[\u00ad\u200b\u200c\u200d\u2060\ufeff]")
SPACES_RE = re.compile("[\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000]")
CITE_RE = re.compile(r"\[([^\[\]\n]{1,200})\]")
ID_TOKEN_RE = re.compile(r"^(?:F\d{3,}|S\d{3,}|E\d{3,}(?::[\w.]+)?|C\d{2,}|K\d+)$")
BARE_ID_RE = re.compile(r"(?<![\w-])(?:[FSE]\d{3,}(?::[\w.]+)?|C\d{2,})(?!\w)")
HEDGE_RE = re.compile(r"bedömning|antagande|hypotes|vår tolkning", re.IGNORECASE)
MISSING = object()
PILOT_HELP = ('Skriv out/pilot.json som [{"unit": "T1-01", "tokens": 180000, "minutes": 12, "searches": 10}, ...] '
              "(en rad per pilotenhet) eller ange --tokens-per-unit, --minutes-per-unit och --searches-per-unit.")


# ---------------------------------------------------------------- basics

def R(*parts):
    return ROOT.joinpath(*parts)


def rel(p):
    try:
        return Path(p).resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return str(p)


def resolve(p):
    p = Path(p)
    return p if p.is_absolute() or p.exists() else R(p)


def fail(msg):
    print(msg)
    raise SystemExit(1)


def short(errs, n=3):
    return "; ".join(errs) if len(errs) <= n else "; ".join(errs[:n]) + f"; (+{len(errs) - n} till)"


def clip(text, n=90):
    t = re.sub(r"\s+", " ", str(text)).strip()
    return t if len(t) <= n else t[:n] + "..."


def pct(x):
    return "-" if x is None else f"{x * 100:.0f} %"


def fmt(n):
    return f"{int(round(n)):,}".replace(",", " ")


def num(s):
    m = re.search(r"\d+", s.name if isinstance(s, Path) else str(s))
    return int(m.group()) if m else 0


def write_text(path, text):
    """Atomic write: tmp file plus os.replace."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def write_json(path, value):
    write_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def write_jsonl(path, rows):
    write_text(path, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))


def read_jsonl(path):
    rows = []
    if Path(path).exists():
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return [r for r in rows if isinstance(r, dict)]


def parse_json(path, want=None):
    """(data, error, note). note says where JSON starts when the file has text around it."""
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        return None, f"kan inte läsa {path}: {e}", None
    try:
        return json.loads(text), None, None
    except json.JSONDecodeError as e:
        first = e
    dec = json.JSONDecoder()
    opener = {dict: "{", list: "["}.get(want, "{[")
    for n, m in enumerate(re.finditer("[" + re.escape(opener) + "]", text)):
        if n >= 200:
            break
        try:
            data = dec.raw_decode(text, m.start())[0]
        except json.JSONDecodeError:
            continue
        if want and not isinstance(data, want):
            continue
        line = text.count("\n", 0, m.start()) + 1
        col = m.start() - text.rfind("\n", 0, m.start())
        return data, None, (f"text runt JSON: skriv ren JSON utan kodstaket eller kommentarer "
                            f"(JSON börjar på rad {line}, kolumn {col})")
    return None, f"ogiltig JSON: {first}", None


def load_config_json(path, want):
    data, err, note = parse_json(path, want)
    if err or note or not isinstance(data, want):
        fail(f"FEL: {rel(path)}: {err or note or 'fel typ på toppnivån'}")
    return data


def load_cfg():
    p = R("config", "swarm.json")
    if not p.exists():
        fail(f"FEL: {p} saknas. Kör från projektroten eller ange --root.")
    return load_config_json(p, dict)


def load_units():
    p = R("config", "units.json")
    if not p.exists():
        fail(f"FEL: {p} saknas.")
    units = load_config_json(p, list)
    if any(not isinstance(u, dict) or not isinstance(u.get("id"), str) or not u["id"].strip() for u in units):
        fail("FEL: config/units.json har poster utan id. Kör units.")
    return units


def load_claims():
    p = R("config", "claims.json")
    return load_config_json(p, list) if p.exists() else []


def budget(cfg, key):
    return (cfg.get("budgets") or {}).get(key, BUDGET_DEFAULTS[key])


def qa_cfg(cfg, key):
    return (cfg.get("qa") or {}).get(key, QA_DEFAULTS[key])


def track_of(u):
    return str(u.get("track") or u["id"].split("-")[0])


def get_path(obj, path, default=None):
    for part in path.split("."):
        if not isinstance(obj, dict) or part not in obj:
            return default
        obj = obj[part]
    return obj


def set_path(obj, path, value):
    parts = path.split(".")
    for part in parts[:-1]:
        if not isinstance(obj.get(part), dict):
            obj[part] = {}
        obj = obj[part]
    obj[parts[-1]] = value


def is_null(v):
    return v is None or v == []


def same(a, b):
    if isinstance(a, str) and isinstance(b, str):
        return a.strip().casefold() == b.strip().casefold()
    return a == b


def norm_text(s):
    return re.sub(r"[^\w]+", " ", str(s or "").lower()).strip()


def qnorm(s, ci=False):
    """Quote normalisation: removes typographic differences only, never words."""
    s = unicodedata.normalize("NFKC", str(s or ""))
    s = INVISIBLE_RE.sub("", s)
    s = SPACES_RE.sub(" ", s).translate(QUOTE_MAP)
    s = re.sub(r"\s+", " ", s).strip()
    return s.casefold() if ci else s


# ---------------------------------------------------------------- urls and names

def split_url(u):
    u = str(u or "").strip()
    if not u:
        return None
    if "://" not in u:
        u = "http://" + u
    try:
        return urlsplit(u)
    except ValueError:
        return None


def host_of(u):
    p = split_url(u)
    h = (p.hostname or "").lower() if p else ""
    return h[4:] if h.startswith("www.") else h


def norm_url(u):
    """Comparable URL: host without www, no scheme, single and no trailing slashes, no tracking parameters."""
    u = str(u or "").strip()
    if re.match(r"^[a-z][a-z0-9+.-]*:(?!//)", u, re.IGNORECASE) and not u.lower().startswith(("http:", "https:")):
        return re.sub(r"\s+", " ", u)  # non-web identifiers such as intern:...
    p = split_url(u)
    if not p:
        return ""
    path = re.sub(r"/+$", "", re.sub(r"/{2,}", "/", p.path))
    q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
         if not (k.lower().startswith("utm_") or k.lower() in TRACKING)]
    query = urlencode(sorted(q))
    return host_of(u) + path + ("?" + query if query else "")


def reg_host(h):
    parts = h.split(".")
    if len(parts) >= 3 and ".".join(parts[-2:]) in PLATFORM_HOSTS:
        return ".".join(parts[-3:])
    if len(parts) >= 3 and parts[-2] in SECOND_LEVEL and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def entity_host(u):
    h = host_of(u)
    if not h or "." not in h:
        return None
    r = reg_host(h)
    return None if h in GENERIC_HOSTS or r in GENERIC_HOSTS else r


def name_key(name):
    s = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower()
    toks = re.findall(r"[a-z0-9]+", s.replace("a/s", "as").replace(".", ""))
    while len(toks) > 1 and toks[-1] in LEGAL_SUFFIXES:
        toks.pop()
    while len(toks) > 1 and toks[0] in LEGAL_SUFFIXES:
        toks.pop(0)
    return "".join(toks)


def entity_names(e):
    names = [e.get("name")] + list(e.get("aliases") or [])
    return {name_key(n) for n in names if isinstance(n, str)} - {""}


def matches_entity(match, e):
    """A correction or always_include string matches on name, alias or host."""
    if name_key(match) in entity_names(e):
        return True
    m = str(match).strip()
    return bool("." in m and " " not in m and entity_host(m) and entity_host(m) == entity_host(e.get("url")))


def first_url(f):
    for s in f.get("sources") or []:
        if isinstance(s, dict) and str(s.get("url") or "").strip():
            return s["url"]
    return ""


# ---------------------------------------------------------------- validation

def spec_error(value, spec):
    if not isinstance(spec, dict):
        return "ogiltig fältspec i config.fields"
    t = str(spec.get("type", ""))
    nullable = t.endswith("|null")
    if "enum" in spec:
        if value is None and (None in spec["enum"] or nullable):
            return None
        return None if value in spec["enum"] else f"{value!r} finns inte i {spec['enum']}"
    base = t[:-5] if nullable else t
    if value is None:
        return None if nullable else "null är inte tillåtet"
    checks = {"string": lambda v: isinstance(v, str), "bool": lambda v: isinstance(v, bool),
              "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
              "list": lambda v: isinstance(v, list)}
    if base not in checks:
        return f"okänd typ {t!r} i config.fields"
    return None if checks[base](value) else f"ska vara {base}, är {type(value).__name__}"


# Fields copied verbatim from sources keep their own punctuation.
VERBATIM_KEYS = ("quote", "title")


def walk_strings(obj, path=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k not in VERBATIM_KEYS:
                yield from walk_strings(v, f"{path}.{k}" if path else k)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from walk_strings(v, f"{path}[{i}]")
    elif isinstance(obj, str):
        yield path, obj


def style_errors(data):
    errs = []
    for p, s in walk_strings(data):
        if DASH_RE.search(s):
            errs.append(f"{p}: tankstreck (U+2013/U+2014), skriv om med komma, punkt eller bindestreck")
        if EMOJI_RE.search(s):
            errs.append(f"{p}: emoji")
    return errs


def check_rows(rows, where, label, fetched, qmax, errs, need_field=False):
    """Checks source or evidence rows. Returns (has_url, has_read_quote)."""
    if not isinstance(rows, list):
        errs.append(f"{where}: {label} är inte en lista")
        return False, False
    has_url = has_rq = False
    for j, s in enumerate(rows, 1):
        w = f"{where} {label} {j}"
        if not isinstance(s, dict):
            errs.append(f"{w}: inte ett objekt")
            continue
        url = s.get("url")
        ok_url = isinstance(url, str) and bool(url.strip())
        if not ok_url:
            errs.append(f"{w}: saknar url")
        if need_field and not (isinstance(s.get("field"), str) and s["field"].strip()):
            errs.append(f"{w}: saknar field")
        if "read" in s and not isinstance(s["read"], bool):
            errs.append(f"{w}: read ska vara true eller false")
        q = s.get("quote")
        if q is not None and not isinstance(q, str):
            errs.append(f"{w}: quote ska vara text")
            q = None
        if s.get("read") is True and ok_url and norm_url(url) not in fetched:
            errs.append(f"{w}: read=true men {url} finns inte i fetched")
        if q and len(q.split()) > qmax:
            errs.append(f"{w}: citatet har {len(q.split())} ord, max {qmax}")
        has_url = has_url or ok_url
        has_rq = has_rq or (s.get("read") is True and ok_url and bool(q and q.strip()))
    return has_url, has_rq


def detect_type(data):
    if isinstance(data, dict):
        for t in ("findings", "entities", "verdicts"):
            if t in data:
                return t
    return None


def validate(data, cfg, ftype):
    errs, warns = [], []
    missing = [k for k in TOP_KEYS[ftype] if k not in data]
    if missing:
        errs.append("saknar nycklar: " + ", ".join(missing))
    if not isinstance(data.get("unit_id"), str) or not data.get("unit_id"):
        errs.append("unit_id saknas eller är inte text")
    for k in TOP_KEYS[ftype][1:]:
        if k in data and k != "summary" and not isinstance(data[k], list):
            errs.append(f"{k} är inte en lista")

    def lst(k):
        return data.get(k) if isinstance(data.get(k), list) else []

    fetched = {norm_url(u) for u in lst("fetched") if isinstance(u, str)}
    qmax = budget(cfg, "quote_max_words")
    hyps = set(cfg.get("hypotheses") or [])
    fields = cfg.get("fields") or {}
    items = lst(ftype)
    for i, it in enumerate(items, 1):
        w = f"{ITEM_LABEL[ftype]} {i}"
        if not isinstance(it, dict):
            errs.append(f"{w}: inte ett objekt")
            continue
        if ftype == "findings":
            miss = [k for k in FINDING_KEYS if k not in it]
            if miss:
                errs.append(f"{w}: saknar {', '.join(miss)}")
            for k in ("claim", "detail", "implication"):
                if k in it and not isinstance(it[k], str):
                    errs.append(f"{w}: {k} ska vara text")
            if not str(it.get("claim") or "").strip():
                errs.append(f"{w}: tomt claim")
            st = it.get("status")
            if st not in STATUSES:
                errs.append(f"{w}: ogiltig status {st!r}, välj {', '.join(STATUSES)}")
            has_url, has_rq = check_rows(it.get("sources", []), w, "källa", fetched, qmax, errs)
            if st == "VERIFIERAT" and not has_rq:
                errs.append(f"{w}: VERIFIERAT kräver en källa med read=true och ordagrant quote")
            if st == "INDIKATION" and not has_url:
                errs.append(f"{w}: INDIKATION kräver minst en källa med url")
            hy = it.get("hypotheses", [])
            if not isinstance(hy, list):
                errs.append(f"{w}: hypotheses är inte en lista")
                hy = []
            for h in hy:
                if not isinstance(h, dict):
                    errs.append(f"{w}: hypotes {h!r} ska vara ett objekt med id och effect")
                    continue
                if h.get("id") not in hyps:
                    errs.append(f"{w}: okänt hypotes-id {h.get('id')!r} (finns: {', '.join(sorted(hyps)) or 'inga'})")
                if h.get("effect") not in EFFECTS:
                    errs.append(f"{w}: effect {h.get('effect')!r}, välj {', '.join(EFFECTS)}")
            for path, spec in fields.items():
                v = get_path(it, path, MISSING)
                if v is MISSING:
                    errs.append(f"{w}: saknar fältet {path}")
                elif spec_error(v, spec):
                    errs.append(f"{w}.{path}: {spec_error(v, spec)}")
        elif ftype == "entities":
            w = f"{w} ({it.get('name')})" if it.get("name") else w
            if not isinstance(it.get("name"), str) or not it["name"].strip():
                errs.append(f"{w}: saknar name")
            if it.get("url") is not None and not isinstance(it.get("url"), str):
                errs.append(f"{w}: url ska vara text eller null")
            if not isinstance(it.get("aliases", []), list):
                errs.append(f"{w}: aliases är inte en lista")
            ev = it.get("evidence", [])
            check_rows(ev, w, "evidens", fetched, qmax, errs, need_field=True)
            ev_fields = {r.get("field") for r in ev if isinstance(r, dict) and str(r.get("url") or "").strip()} \
                if isinstance(ev, list) else set()
            for path, spec in fields.items():
                v = get_path(it, path, MISSING)
                if v is MISSING:
                    errs.append(f"{w}: saknar fältet {path} (null betyder okänt)")
                    continue
                if spec_error(v, spec):
                    errs.append(f"{w}.{path}: {spec_error(v, spec)}")
                if not is_null(v) and path not in ev_fields:
                    errs.append(f"{w}: {path} = {v!r} saknar evidensrad med url för fältet")
        else:
            vid = it.get("id")
            w = f"{w} ({vid})" if vid else w
            if not isinstance(vid, str) or not vid.strip():
                errs.append(f"{w}: saknar id")
            vd = it.get("verdict")
            if vd not in VERDICTS:
                errs.append(f"{w}: ogiltigt verdict {vd!r}, välj {', '.join(VERDICTS)}")
            _, has_rq = check_rows(it.get("sources", []), w, "källa", fetched, qmax, errs)
            if vd in NEEDS_QUOTE and not has_rq:
                errs.append(f"{w}: {vd} kräver en läst källa (read=true) med quote")
            if vd in ("DELVIS", "HÅLLER_INTE") and not str(it.get("correction") or "").strip():
                errs.append(f"{w}: {vd} kräver correction")
    if ftype == "verdicts":
        dup = [k for k, n in Counter(v.get("id") for v in items if isinstance(v, dict)).items() if n > 1]
        if dup:
            errs.append(f"samma id flera gånger: {', '.join(map(str, dup))}")
    errs += style_errors(data)
    if ftype == "findings" and len(items) < budget(cfg, "min_findings"):
        warns.append(f"{len(items)} fynd, färre än min_findings {budget(cfg, 'min_findings')}")
    if len(lst("searches")) > 1.5 * budget(cfg, "searches_per_unit"):
        warns.append(f"{len(lst('searches'))} sökningar, över 1,5 x searches_per_unit {budget(cfg, 'searches_per_unit')}")
    if len(lst("fetched")) > budget(cfg, "fetches_per_unit"):
        warns.append(f"{len(lst('fetched'))} hämtningar, över fetches_per_unit {budget(cfg, 'fetches_per_unit')}")
    return errs, warns


def load_unit(path, cfg, expect=None, want=None):
    """(status, errors, warnings, data) with status ok, ogiltig or saknas."""
    if not Path(path).exists():
        return "saknas", [], [], None
    data, err, note = parse_json(path, dict)
    if err:
        return "ogiltig", [err], [], None
    ftype = detect_type(data)
    if not ftype:
        return "ogiltig", ["okänd filtyp: saknar findings, entities eller verdicts"], [], data
    errs, warns = validate(data, cfg, ftype)
    if note:
        errs.insert(0, note)
    if want and ftype != want:
        errs.insert(0, f"filen är av typen {ftype}, väntade {want}")
    if expect and data.get("unit_id") != expect:
        errs.append(f"unit_id {data.get('unit_id')!r} ska vara {expect!r} (filnamnet)")
    return ("ogiltig" if errs else "ok"), errs, warns, data


def stats(data):
    ftype = detect_type(data)
    items = [x for x in data.get(ftype) or [] if isinstance(x, dict)]
    if ftype == "findings":
        good = sum(1 for f in items if f.get("status") == "VERIFIERAT")
    elif ftype == "entities":
        good = sum(len(e.get("evidence") or []) for e in items)
    else:
        good = sum(1 for v in items if v.get("verdict") == "HÅLLER")
    return len(items), good, len(data.get("searches") or []), LABELS[ftype]


def raw_path(uid, rnd=1):
    return R("out", "raw", f"{uid}.json" if rnd == 1 else f"{uid}.r2.json")


# ---------------------------------------------------------------- units, check, status, mark, pending

def cmd_units(args):
    cfg = load_cfg()
    p = R("config", "units.json")
    units = load_config_json(p, list) if p.exists() else fail(f"FEL: {p} saknas.")
    hyps = set(cfg.get("hypotheses") or [])
    ids = [u.get("id") for u in units if isinstance(u, dict)]
    counts = Counter(ids)
    n_err = 0
    for i, u in enumerate(units, 1):
        errs, warns = [], []
        if not isinstance(u, dict):
            print(f"post {i}: FEL: inte ett objekt")
            n_err += 1
            continue
        uid = u.get("id")
        if not isinstance(uid, str) or not uid.strip():
            errs.append("saknar id")
        elif counts[uid] > 1:
            errs.append("id förekommer flera gånger")
        elif not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", uid):
            errs.append("id får bara innehålla bokstäver, siffror, - och _ (blir filnamn)")
        mission = u.get("mission")
        if not isinstance(mission, str) or not mission.strip():
            errs.append("tom mission")
        else:
            others = [o for o in ids if isinstance(o, str) and o and o != uid
                      and re.search(r"(?<![\w-])" + re.escape(o) + r"(?![\w-])", mission)]
            if others:
                errs.append(f"mission hänvisar till annan enhet: {', '.join(others)} (agenten ser bara sin egen enhet)")
            phrases = [ph for ph in REF_PHRASES if ph in mission.lower()]
            if phrases:
                warns.append(f"mission kan hänvisa utanför enheten: {', '.join(phrases)}")
        hyp = u.get("hyp", [])
        if not isinstance(hyp, list):
            errs.append("hyp är inte en lista")
        elif [h for h in hyp if h not in hyps]:
            errs.append(f"okänt hypotes-id: {', '.join(map(str, [h for h in hyp if h not in hyps]))}")
        if "seeds" in u and not isinstance(u["seeds"], list):
            errs.append("seeds är inte en lista")
        if not u.get("track") and isinstance(uid, str) and uid:
            warns.append(f"saknar track, spåret blir {track_of(u)}")
        n_err += bool(errs)
        print(f"{uid}  " + (f"FEL: {'; '.join(errs)}" if errs else "ok") + "".join(f" | VARNING: {w}" for w in warns))
    claim_errs = 0
    if cfg.get("kind") == "claims":
        claims = load_claims()
        tracks = {track_of(u) for u in units if isinstance(u, dict) and u.get("id")} | set(ids)
        cc = Counter(c.get("id") for c in claims if isinstance(c, dict))
        for c in claims:
            if not isinstance(c, dict):
                print("claims.json: FEL: post är inte ett objekt")
                claim_errs += 1
                continue
            cid, errs = c.get("id"), []
            if not re.fullmatch(r"C\d{2,}", str(cid)):
                errs.append("id ska vara C01, C02 ...")
            elif cc[cid] > 1:
                errs.append("id förekommer flera gånger")
            if not str(c.get("claim") or "").strip():
                errs.append("tomt claim")
            warn = "" if str(c.get("quote") or "").strip() else " | VARNING: saknar quote"
            if c.get("track") and c["track"] not in tracks:
                warn += f" | VARNING: spåret {c['track']} har ingen enhet"
            claim_errs += bool(errs)
            if errs or warn:
                print(f"{cid}  " + (f"FEL: {'; '.join(errs)}" if errs else "ok") + warn)
        print(f"CLAIMS: {len(claims)} i registret, {claim_errs} med fel")
    need = len(units) * budget(cfg, "searches_per_unit")
    if need > budget(cfg, "search_cap"):
        print(f"VARNING: {len(units)} enheter x {budget(cfg, 'searches_per_unit')} sökningar = {need}, "
              f"över search_cap {budget(cfg, 'search_cap')}")
    print(f"SUMMERING: {len(units)} enheter, {n_err} med fel")
    return 1 if n_err or claim_errs else 0


def cmd_check(args):
    cfg = load_cfg()
    path = resolve(args.file)
    expect = want = None
    if path.parent.name == "raw":
        expect = re.sub(r"(\.r2)?\.json$", "", path.name)
        want = KIND_TYPE.get(cfg.get("kind"))
    elif path.name.startswith("verdicts_"):
        want = "verdicts"
    st, errs, warns, data = load_unit(path, cfg, expect, want)
    if st == "saknas":
        fail(f"FEL: {path} finns inte")
    ftype = detect_type(data)
    if expect and R("config", "units.json").exists():
        units = parse_json(R("config", "units.json"), list)[0] or []
        if expect not in {u.get("id") for u in units if isinstance(u, dict)}:
            errs.append(f"{expect} finns inte i config/units.json")
    if ftype == "verdicts":
        ids = [v.get("id") for v in data.get("verdicts") or [] if isinstance(v, dict)]
        if expect and cfg.get("kind") == "claims":
            known = {c.get("id") for c in load_claims() if isinstance(c, dict)}
            errs += [f"okänt claim-id {i}" for i in ids if i not in known]
        if path.parent.name.startswith("round"):
            sampled = {it.get("id") for c in path.parent.glob("chunk_*.json")
                       for it in (parse_json(c, dict)[0] or {}).get("items", []) if isinstance(it, dict)}
            if sampled:
                warns += [f"{i} finns inte i rundans chunkar" for i in ids if i not in sampled]
    head = f"{rel(path)}: {ftype or 'okänd typ'}"
    if ftype:
        n, v, s, lab = stats(data)
        head += f", {n} {lab[0]}, {v} {lab[1]}, {s} sökningar"
    print(f"{head}: " + (f"FEL ({len(errs)})" if errs else "OK"))
    for e in errs:
        print(f"- {e}")
    for w in warns:
        print(f"VARNING: {w}")
    return 1 if errs else 0


def load_attempts():
    data = parse_json(R("out", "attempts.json"), dict)[0] if R("out", "attempts.json").exists() else None
    return data if isinstance(data, dict) else {}


def cmd_status(args):
    cfg, units = load_cfg(), load_units()
    attempts, maxa = load_attempts(), budget(cfg, "max_attempts")
    want = KIND_TYPE.get(cfg.get("kind"))
    lab = LABELS.get(want or "findings")
    cnt, tot = Counter(), [0, 0, 0]
    for u in units:
        uid = u["id"]
        st, errs, warns, data = load_unit(raw_path(uid), cfg, uid, want)
        att = attempts.get(uid, 0)
        if st == "ok":
            n, v, s, lab = stats(data)
            tot = [tot[0] + n, tot[1] + v, tot[2] + s]
            line = f"ok        {n:3} {lab[0]} {v:3} {lab[1]} {s:3} sökningar" + \
                   (f" ({len(warns)} varningar)" if warns else "")
            key = "ok"
        elif att >= maxa:
            line, key = f"GIVEN_UP  ({att} försök; {'saknas' if st == 'saknas' else short(errs)})", "GIVEN_UP"
        elif st == "saknas":
            line, key = f"saknas    ({att} försök)", "saknas"
        else:
            line, key = f"ogiltig   ({att} försök) {short(errs)}", "ogiltig"
        cnt[key] += 1
        st2, errs2, _, data2 = load_unit(raw_path(uid, 2), cfg, uid, want)
        if st2 == "ok":
            n, v, s, lab = stats(data2)
            tot = [tot[0] + n, tot[1] + v, tot[2] + s]
            line += f" | r2 ok {n} {lab[0]} {v} {lab[1]} {s} sökningar"
        elif st2 == "ogiltig":
            line += f" | r2 ogiltig: {short(errs2)}"
        print(f"{uid:10} {line}")
    print(f"SUMMERING: {cnt['ok']} ok, {cnt['ogiltig']} ogiltiga, {cnt['saknas']} saknas, {cnt['GIVEN_UP']} GIVEN_UP "
          f"av {len(units)} | {tot[0]} {lab[0]}, {tot[1]} {lab[1]}, {tot[2]} sökningar (inkl. r2)")
    return 0


def cmd_mark(args):
    load_cfg()
    known = {u["id"] for u in load_units()}
    ids = list(dict.fromkeys(x.strip() for x in args.ids.split(",") if x.strip()))
    bad = [i for i in ids if i not in known]
    if bad:
        fail(f"FEL: okända id: {', '.join(bad)}")
    attempts = load_attempts()
    for i in ids:
        attempts[i] = attempts.get(i, 0) + 1
    write_json(R("out", "attempts.json"), attempts)
    print("MARKERADE: " + ", ".join(f"{i} (försök {attempts[i]})" for i in ids))
    return 0


def cmd_pending(args):
    cfg, units = load_cfg(), load_units()
    attempts, maxa = load_attempts(), budget(cfg, "max_attempts")
    want = KIND_TYPE.get(cfg.get("kind"))
    pend, given = [], []
    for u in units:
        if load_unit(raw_path(u["id"]), cfg, u["id"], want)[0] == "ok":
            continue
        (given if attempts.get(u["id"], 0) >= maxa else pend).append(u["id"])
    print(f"PENDING ({len(pend)}): {','.join(pend)}")
    print(f"NÄSTA VÅG: {','.join(pend[:budget(cfg, 'parallel')])}")
    print(f"GIVEN_UP ({len(given)}): {','.join(given)}")
    return 0


# ---------------------------------------------------------------- merge

def collect_docs(cfg, units):
    want = KIND_TYPE.get(cfg.get("kind"))
    docs, invalid = {}, []
    for u in units:
        for rnd in (1, 2):
            st, errs, _, data = load_unit(raw_path(u["id"], rnd), cfg, u["id"], want)
            if st == "ok":
                docs.setdefault(u["id"], {})[rnd] = data
            elif st == "ogiltig":
                invalid.append(f"{raw_path(u['id'], rnd).name}: {short(errs)}")
    return docs, invalid


def add_source(src, s, cite):
    k = norm_url(s.get("url"))
    if not k:
        return None
    r = src.get(k)
    if r is None:
        r = src[k] = {"id": f"S{len(src) + 1:03d}", "url": str(s["url"]).strip(), "title": "", "published": "",
                      "read_any": False, "cited_by": []}
    r["title"] = r["title"] or str(s.get("title") or "")
    r["published"] = r["published"] or str(s.get("published") or "")
    r["read_any"] = r["read_any"] or s.get("read") is True
    if cite not in r["cited_by"]:
        r["cited_by"].append(cite)
    return r["id"]


def write_sources(src):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["id", "url", "title", "published", "read_any", "cited_by"])
    for r in src.values():
        w.writerow([r["id"], r["url"], r["title"], r["published"], "true" if r["read_any"] else "false",
                    " ".join(r["cited_by"])])
    write_text(R("out", "sources.csv"), buf.getvalue())


def write_gaps(units, docs, head=()):
    md = ["# Luckor", ""]
    for title, lines in head:
        md += [f"## {title}", ""] + (lines or ["- inga"]) + [""]
    missing = [f"- {u['id']} {u.get('title') or ''}".rstrip() for u in units if u["id"] not in docs]
    md += ["## Enheter utan giltig fil", ""] + (missing or ["- inga"]) + [""]
    qs = OrderedDict()
    for u in units:
        for d in docs.get(u["id"], {}).values():
            items = list(d.get("questions") or []) + [v.get("question") for v in d.get("verdicts") or []
                                                       if isinstance(v, dict)]
            for q in items:
                if isinstance(q, str) and q.strip():
                    rec = qs.setdefault(norm_text(q), [q.strip(), []])
                    if u["id"] not in rec[1]:
                        rec[1].append(u["id"])
    md += ["## Frågor till kunden (deduplicerade)", ""]
    md += [f"- {q} ({', '.join(us)})" for q, us in qs.values()] or ["- inga"]
    md += ["", "## Sökt men inte belagt, ej läsbart", ""]
    n_nf = 0
    for u in units:
        items = [str(x).strip() for d in docs.get(u["id"], {}).values() for x in d.get("not_found") or []]
        if items:
            n_nf += len(items)
            md += [f"### {u['id']}"] + [f"- {x}" for x in items] + [""]
    if not n_nf:
        md.append("- inga")
    write_text(R("out", "gaps.md"), "\n".join(md).rstrip() + "\n")
    return len(qs)


def finding_md(f, src, fields):
    lines = [f"### {f['id']} [{f.get('status')}] {f.get('claim')}",
             f"- Enhet: {f['unit_id']}" + (" (omkörning)" if f.get("round") == 2 else "")]
    if f.get("detail"):
        lines.append(f"- Detalj: {f['detail']}")
    if fields:
        lines.append("- Fält: " + ", ".join(f"{p}={json.dumps(get_path(f, p), ensure_ascii=False)}" for p in fields))
    hy = ", ".join(f"{h.get('id')} {h.get('effect')}" for h in f.get("hypotheses") or [] if isinstance(h, dict))
    if hy:
        lines.append(f"- Hypoteser: {hy}")
    if f.get("implication"):
        lines.append(f"- Implikation: {f['implication']}")
    for s in f.get("sources") or []:
        if isinstance(s, dict) and s.get("url"):
            sid = (src.get(norm_url(s["url"])) or {}).get("id", "?")
            lines.append(f"- {sid} {'läst' if s.get('read') is True else 'ej läst'}: {s.get('title') or ''} "
                         f"({s.get('published') or 'odaterad'}) {s['url']}")
            if s.get("quote"):
                lines.append(f"  - Citat: \"{s['quote']}\"")
    return "\n".join(lines) + "\n"


def write_digests(units, docs, findings, src, fields):
    tracks = OrderedDict()
    for u in units:
        tracks.setdefault(track_of(u), []).append(u)
    order = {s: i for i, s in enumerate(STATUSES)}
    for t, tus in tracks.items():
        fs = sorted([f for f in findings if f["track"] == t], key=lambda f: (order.get(f.get("status"), 9), num(f["id"])))
        nv = sum(1 for f in fs if f.get("status") == "VERIFIERAT")
        md = [f"# Spår {t}: underlag för spårsyntes", "",
              f"{len(fs)} fynd, {nv} VERIFIERAT. Citera fynden med id, aldrig enheternas sammanfattningar.", "",
              "## Enheter", ""]
        md += [f"- {u['id']} {u.get('title') or ''}: {u.get('mission') or ''}" +
               ("" if u["id"] in docs else " (SAKNAS: ingen giltig fil)") for u in tus]
        md += ["", "## Enheternas sammanfattningar och motbevis", ""]
        for u in tus:
            for rnd, d in sorted(docs.get(u["id"], {}).items()):
                md += [f"### {u['id']}" + (" omkörning" if rnd == 2 else ""), str(d.get("summary") or "")]
                if d.get("counter_evidence"):
                    md += ["Motbevis enligt enheten:"] + [f"- {x}" for x in d["counter_evidence"]]
                md.append("")
        md += ["## Fynd", ""] + [finding_md(f, src, fields) for f in fs]
        write_text(R("out", "digests", re.sub(r"[^\w.-]+", "_", t) + ".md"), "\n".join(md))
    return list(tracks)


def hyp_texts():
    out = {}
    p = R("config", "context.md")
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^\W*(H\d+)\b\W*(.*)$", line)
            if m and m.group(1) not in out:
                out[m.group(1)] = m.group(2).strip()
    return out


def write_matrix(cfg, findings):
    hyps = cfg.get("hypotheses") or []
    if not hyps:
        return {}
    texts, rows, details, result = hyp_texts(), [], [], OrderedDict()
    for h in hyps:
        groups = {"stödjer": [], "motsäger": [], "neutral": []}
        for f in findings:
            for x in f.get("hypotheses") or []:
                if isinstance(x, dict) and x.get("id") == h:
                    groups.get(x.get("effect"), groups["neutral"]).append(f)
        sup, con = groups["stödjer"], groups["motsäger"]
        sw = sum(WEIGHT.get(f.get("status"), 0) for f in sup)
        cw = sum(WEIGHT.get(f.get("status"), 0) for f in con)
        sc, cc = Counter(f.get("status") for f in sup), Counter(f.get("status") for f in con)
        doms = {reg_host(host_of(s.get("url"))) for f in sup if WEIGHT.get(f.get("status"), 0) > 0
                for s in f.get("sources") or [] if isinstance(s, dict) and host_of(s.get("url"))}
        flags = []
        if sw > 0 and cw == 0:
            flags.append("KONFIRMATIONSRISK")
        if sw > 0 and len(doms) == 1:
            flags.append("EN KÄLLA")
        if sc["VERIFIERAT"] == 0:
            flags.append("SVAG")
        result[h] = {"support": sw, "against": cw, "flags": flags}
        vih = lambda c: f"{c['VERIFIERAT']}/{c['INDIKATION']}/{c['HYPOTES']}"  # noqa: E731
        rows.append(f"| {h} | {vih(sc)} | {sw} | {vih(cc)} | {cw} | {len(groups['neutral'])} | {len(doms)} | "
                    f"{', '.join(flags)} |")
        ids = lambda fs: ", ".join(f"{f['id']} ({f.get('status')})" for f in fs) or "inga"  # noqa: E731
        details += [f"### {h} {', '.join(flags)}".rstrip(), "", texts.get(h, ""), "",
                    f"Stödjer: {ids(sup)}", "", f"Motsäger: {ids(con)}", "",
                    f"Neutral: {ids(groups['neutral'])}", ""]
    md = ["# Hypotesmatris", "",
          "Vikt per fynd: VERIFIERAT 3, INDIKATION 2, HYPOTES 0 (räknas aldrig som stöd). Flaggor: KONFIRMATIONSRISK "
          "(stöd men inget emot), EN KÄLLA (allt stöd från en domän), SVAG (inget VERIFIERAT stöd).", "",
          "| Hypotes | Stöd V/I/H | Stöd viktat | Emot V/I/H | Emot viktat | Neutral | Domäner (stöd) | Flaggor |",
          "|---|---|---|---|---|---|---|---|", *rows, "", *details]
    write_text(R("out", "matrix.md"), "\n".join(md))
    return result


def merge_findings(cfg, units, docs, invalid):
    fields = cfg.get("fields") or {}
    findings, src, dupes, seen = [], OrderedDict(), 0, set()
    # All regular files first, then all reruns, so adding an r2 file never shifts existing F-ids.
    for rnd in (1, 2):
        for u in units:
            for f in (docs.get(u["id"], {}).get(rnd) or {}).get("findings", []):
                key = (u["id"], norm_text(f.get("claim")), norm_url(first_url(f)))
                if key in seen:
                    dupes += 1
                    continue
                seen.add(key)
                fid = f"F{len(findings) + 1:03d}"
                sids = []
                for s in f.get("sources") or []:
                    sid = add_source(src, s, fid) if isinstance(s, dict) else None
                    if sid and sid not in sids:
                        sids.append(sid)
                rec = {"id": fid, "unit_id": u["id"], "track": track_of(u), "round": rnd}
                rec.update({k: v for k, v in f.items() if k not in rec and k != "source_ids"})
                rec["source_ids"] = sids
                findings.append(rec)
    write_jsonl(R("out", "findings.jsonl"), findings)
    write_sources(src)
    tracks = write_digests(units, docs, findings, src, fields)
    hyp = write_matrix(cfg, findings)
    v_per = Counter(f["unit_id"] for f in findings if f.get("status") == "VERIFIERAT")
    minv = budget(cfg, "min_verified")
    omkor, still = [], []
    for u in units:
        if u["id"] in docs and v_per[u["id"]] < minv:
            (still if raw_path(u["id"], 2).exists() else omkor).append(u["id"])
    breaks = [f"- {u['id']}: {b}" for u in units for d in docs.get(u["id"], {}).values()
              for b in d.get("premise_breaks") or []]
    n_q = write_gaps(units, docs, [
        (f"Premissbrott ({len(breaks)})", breaks),
        (f"OMKÖR (färre än {minv} VERIFIERAT)", [f"- {i}: {v_per[i]} VERIFIERAT" for i in omkor] +
         [f"- {i}: {v_per[i]} VERIFIERAT efter omkörning, kör inte om igen" for i in still])])
    by_status = Counter(f.get("status") for f in findings)
    searches = sum(len(d.get("searches") or []) for dd in docs.values() for d in dd.values())
    write_json(R("out", "merge_stats.json"), {
        "kind": cfg.get("kind"), "units": len(units), "units_valid": len(docs),
        "reruns": sum(1 for dd in docs.values() if 2 in dd), "findings": len(findings),
        "duplicates_removed": dupes, "by_status": {s: by_status[s] for s in STATUSES}, "sources": len(src),
        "searches": searches, "omkor": omkor, "under_min_after_rerun": still, "premise_breaks": len(breaks),
        "questions": n_q, "hypotheses": hyp, "invalid": invalid,
        "missing": [u["id"] for u in units if u["id"] not in docs]})
    print(f"MERGE {cfg.get('kind')}: {len(docs)} av {len(units)} enheter med giltig fil, "
          f"{sum(1 for dd in docs.values() if 2 in dd)} omkörningar")
    print(f"FYND: {len(findings)} (" + ", ".join(f"{s} {by_status[s]}" for s in STATUSES) +
          f"), {dupes} dubbletter borttagna, {len(src)} källor, {searches} sökningar")
    print(f"OMKÖR ({len(omkor)}): {','.join(omkor)}")
    if still:
        print(f"UNDER MIN EFTER OMKÖRNING: {','.join(still)}")
    print(f"PREMISSBROTT: {len(breaks)}" + (" (överst i out/gaps.md)" if breaks else ""))
    if hyp:
        print("HYPOTESER: " + " | ".join(f"{h} {', '.join(r['flags']) or 'ok'}" for h, r in hyp.items()))
    for line in invalid:
        print(f"OGILTIG (ignorerad): {line}")
    print(f"SUMMERING: out/findings.jsonl, out/sources.csv, out/digests/ ({len(tracks)} spår), "
          + ("out/matrix.md, " if hyp else "") + "out/gaps.md, out/merge_stats.json")
    return 0


def load_corrections():
    p = R("config", "corrections.json")
    if not p.exists():
        return []
    rows = load_config_json(p, list)
    errs = []
    for i, c in enumerate(rows, 1):
        if not isinstance(c, dict) or not str(c.get("match") or "").strip():
            errs.append(f"post {i}: saknar match")
        elif not c.get("exclude") and (not isinstance(c.get("field"), str) or "value" not in c):
            errs.append(f"post {i} ({c['match']}): kräver field och value, eller exclude: true")
    if errs:
        fail("FEL: config/corrections.json: " + "; ".join(errs))
    return rows


def apply_corrections(ents, conflicts, fields):
    """Corrections are applied last and always win. Removes excluded entities from ents in place.

    Returns (excluded, warnings)."""
    warns, excluded = [], []
    for c in load_corrections():
        hits = [e for e in ents if matches_entity(c["match"], e)]
        if not hits:
            warns.append(f"korrigeringen {c['match']!r} träffar ingen entitet")
            continue
        for e in hits:
            if c.get("exclude"):
                e["excluded_reason"] = c.get("reason") or ""
                ents.remove(e)
                excluded.append(e)
                continue
            if c["field"] not in fields and c["field"] not in IDENTITY:
                warns.append(f"korrigeringen {c['match']!r}: fältet {c['field']} finns inte i config.fields")
            set_path(e, c["field"], c["value"])
            e["evidence"].append({"field": c["field"], "claim": c.get("reason") or f"Korrigering: {c['field']}",
                                  "url": "intern:" + str(c.get("source") or "okänd källa"), "read": False,
                                  "quote": None, "unit_id": "corrections"})
            for k in conflicts:
                if k["entity"] == e["id"] and k["field"] == c["field"]:
                    k["resolved_by"] = "corrections"
    gone = {e["id"] for e in excluded}
    conflicts[:] = [k for k in conflicts if k["entity"] not in gone]
    return excluded, warns


def finish_entity(e, fields):
    unknowns = [x for x in e.get("unknowns") or [] if not isinstance(x, str) or get_path(e, x, None) in (None, [])]
    e["unknowns"] = list(dict.fromkeys(unknowns + [p for p in fields if is_null(get_path(e, p))]))
    e["unknown_share"] = round(sum(1 for p in fields if is_null(get_path(e, p))) / len(fields), 2) if fields else 0.0


def merge_entities(cfg, units, docs, invalid):
    fields = cfg.get("fields") or {}
    top = {p.split(".")[0] for p in fields}
    groups, n_raw = [], 0
    for rnd in (1, 2):
        for u in units:
            for e in (docs.get(u["id"], {}).get(rnd) or {}).get("entities", []):
                n_raw += 1
                host, names = entity_host(e.get("url")), entity_names(e)
                g = next((g for g in groups if host and g["host"] == host), None) or \
                    next((g for g in groups if names & g["names"] and (not host or not g["host"])), None)
                if g is None:
                    g = {"host": None, "names": set(), "members": []}
                    groups.append(g)
                g["host"] = g["host"] or host
                g["names"] |= names
                g["members"].append((u["id"], e))
    ents, conflicts, src = [], [], OrderedDict()
    for gi, g in enumerate(groups, 1):
        eid = f"E{gi:03d}"
        ent = {"id": eid, "name": g["members"][0][1]["name"], "url": None, "aliases": [], "unit_ids": []}
        values, evidence, seen, unknowns, extra = {}, [], set(), [], {}
        for uid, e in g["members"]:
            if uid not in ent["unit_ids"]:
                ent["unit_ids"].append(uid)
            ent["url"] = ent["url"] or e.get("url")
            for n in [e.get("name")] + list(e.get("aliases") or []):
                if isinstance(n, str) and n.strip() and n != ent["name"] and n not in ent["aliases"]:
                    ent["aliases"].append(n)
            rows = [dict(r, unit_id=uid) for r in e.get("evidence") or [] if isinstance(r, dict)]
            for r in rows:
                k = (r.get("field"), norm_url(r.get("url")), norm_text(r.get("claim")))
                if k not in seen:
                    seen.add(k)
                    evidence.append(r)
            for p in fields:
                v = get_path(e, p)
                if not is_null(v):
                    url = next((r.get("url") for r in rows if r.get("field") == p), e.get("url"))
                    values.setdefault(p, []).append((v, uid, url))
            unknowns += [x for x in e.get("unknowns") or [] if x not in unknowns]
            for k, v in e.items():
                if k in IDENTITY or k in top or k in ("id", "unit_ids", "unknown_share", "evidence", "unknowns"):
                    continue
                if isinstance(v, list):
                    extra[k] = extra.get(k, []) + [x for x in v if x not in extra.get(k, [])]
                elif extra.get(k) is None:
                    extra[k] = v
        for p, spec in fields.items():
            vals = values.get(p, [])
            if str(spec.get("type", "")).startswith("list"):
                merged = []
                for v, _, _ in vals:
                    merged += [x for x in v if x not in merged]
                set_path(ent, p, merged if vals else get_path(g["members"][0][1], p))
                continue
            set_path(ent, p, vals[0][0] if vals else None)
            distinct = []
            for v, uid, url in vals:
                if not any(same(v, d["value"]) for d in distinct):
                    distinct.append({"value": v, "unit_id": uid, "url": url})
            if len(distinct) > 1:
                conflicts.append({"entity": eid, "name": ent["name"], "field": p, "values": distinct})
        ent.update(extra)
        ent["evidence"], ent["unknowns"] = evidence, unknowns
        ents.append(ent)
    excluded, warns = apply_corrections(ents, conflicts, fields)
    for e in ents + excluded:
        finish_entity(e, fields)
    for e in ents:
        for r in e["evidence"]:
            add_source(src, r, f"{e['id']}:{r.get('field')}")
    write_jsonl(R("out", "entities.jsonl"), ents)
    write_jsonl(R("out", "excluded.jsonl"), excluded)
    write_json(R("out", "conflicts.json"), conflicts)
    write_sources(src)
    high = [e for e in ents if e["unknown_share"] >= 0.5]
    n_q = write_gaps(units, docs, [("Entiteter med minst hälften av fälten okända",
                                    [f"- {e['id']} {e['name']}: {pct(e['unknown_share'])} okänt" for e in high])])
    mean_unknown = sum(e["unknown_share"] for e in ents) / len(ents) if ents else 0
    searches = sum(len(d.get("searches") or []) for dd in docs.values() for d in dd.values())
    write_json(R("out", "merge_stats.json"), {
        "kind": "entities", "units": len(units), "units_valid": len(docs), "entities_raw": n_raw,
        "entities": len(ents), "excluded": len(excluded), "conflicts": len(conflicts), "sources": len(src),
        "searches": searches, "mean_unknown_share": round(mean_unknown, 2), "questions": n_q,
        "invalid": invalid, "missing": [u["id"] for u in units if u["id"] not in docs]})
    print(f"MERGE entities: {len(docs)} av {len(units)} enheter med giltig fil")
    print(f"ENTITETER: {n_raw} rader blev {len(ents) + len(excluded)} efter dedupe, {len(excluded)} uteslutna, "
          f"{len(conflicts)} konflikter, {len(src)} källor, snitt okänt {pct(mean_unknown)}")
    if conflicts:
        print("KONFLIKTER: " + "; ".join(f"{k['entity']} {k['field']}" for k in conflicts[:10]) +
              (f" (+{len(conflicts) - 10} till)" if len(conflicts) > 10 else ""))
    for w in warns:
        print(f"VARNING: {w}")
    for line in invalid:
        print(f"OGILTIG (ignorerad): {line}")
    print("SUMMERING: out/entities.jsonl, out/excluded.jsonl, out/conflicts.json, out/sources.csv, out/gaps.md, "
          "out/merge_stats.json")
    return 0


def merge_claims(cfg, units, docs, invalid):
    claims = [c for c in load_claims() if isinstance(c, dict)]
    latest, src = {}, OrderedDict()
    for rnd in (1, 2):
        for u in units:
            for v in (docs.get(u["id"], {}).get(rnd) or {}).get("verdicts", []):
                latest[v["id"]] = dict(v, unit_id=u["id"], round=rnd)
    rows, without = [], []
    for c in claims:
        v = latest.get(c.get("id"))
        if not v:
            without.append(c.get("id"))
        row = dict(c)
        for k in ("verdict", "criterion", "confidence", "finding", "correction", "risk", "question", "sources",
                  "unit_id", "round"):
            row[k] = (v or {}).get(k)
        rows.append(row)
        for s in (v or {}).get("sources") or []:
            if isinstance(s, dict):
                add_source(src, s, c.get("id"))
    known = {c.get("id") for c in claims}
    unknown = [i for i in latest if i not in known]
    write_jsonl(R("out", "claims_status.jsonl"), rows)
    write_sources(src)
    n_q = write_gaps(units, docs, [("Claims utan verdict", [f"- {i}" for i in without])])
    cnt = Counter(r["verdict"] for r in rows if r["verdict"])
    rate, n_counted = pass_rate([r["verdict"] for r in rows if r["verdict"]])
    write_json(R("out", "merge_stats.json"), {
        "kind": "claims", "units": len(units), "units_valid": len(docs), "claims": len(claims),
        "with_verdict": len(claims) - len(without), "counts": {v: cnt[v] for v in VERDICTS}, "pass_rate": rate,
        "without_verdict": without, "unknown_ids": unknown, "sources": len(src), "questions": n_q,
        "invalid": invalid})
    print(f"MERGE claims: {len(docs)} av {len(units)} enheter med giltig fil, {len(claims)} claims")
    print("VERDICTS: " + ", ".join(f"{v} {cnt[v]}" for v in VERDICTS) + f" | pass rate {pct(rate)} av {n_counted}")
    print(f"UTAN VERDICT ({len(without)}): {','.join(map(str, without))}")
    if unknown:
        print(f"OKÄNDA ID (finns inte i claims.json): {','.join(unknown)}")
    for line in invalid:
        print(f"OGILTIG (ignorerad): {line}")
    print("SUMMERING: out/claims_status.jsonl, out/sources.csv, out/gaps.md, out/merge_stats.json")
    return 0


def cmd_merge(args):
    cfg, units = load_cfg(), load_units()
    kind = cfg.get("kind")
    if kind not in KINDS:
        fail(f"FEL: okänd kind {kind!r} i config/swarm.json")
    docs, invalid = collect_docs(cfg, units)
    if kind == "entities":
        return merge_entities(cfg, units, docs, invalid)
    if kind == "claims":
        return merge_claims(cfg, units, docs, invalid)
    return merge_findings(cfg, units, docs, invalid)


# ---------------------------------------------------------------- sample and verdicts

def pass_rate(verdicts):
    counted = [v for v in verdicts if v not in NOT_COUNTED]
    return (sum(1 for v in counted if v == "HÅLLER") / len(counted) if counted else None), len(counted)


def strip_cites(text):
    return CITE_RE.sub(lambda m: " " if cite_tokens(m.group(1)) else m.group(0), text)


def cite_tokens(inner):
    toks = [t.strip() for t in re.split(r"[,;]", inner)]
    return toks if toks and all(ID_TOKEN_RE.match(t) for t in toks) else None


def citations(text):
    return [t for m in CITE_RE.finditer(text) for t in (cite_tokens(m.group(1)) or [])]


def has_number(text):
    """True if the text holds a figure other than a pure year or date, an ID or a URL."""
    t = re.sub(r"https?://\S+", " ", strip_cites(text))
    t = re.sub(r"(?<![\w-])(?:[FSEC]\d{2,}(?::[\w.]+)?|K\d+|H\d+|T\d+(?:-\d+)?)(?!\w)", " ", t)
    t = re.sub(r"\b(?:19|20)\d{2}(?:-\d{2}(?:-\d{2})?)?\b", " ", t)
    return bool(re.search(r"\d", t))


def report_path(cfg):
    return resolve((cfg.get("report") or {}).get("path") or "out/rapport.md")


def report_ids(cfg):
    p = report_path(cfg)
    return set(citations(p.read_text(encoding="utf-8"))) if p.exists() else set()


def sample_items(cfg):
    """All verifiable targets as chunk items, plus the reason each is a must-check."""
    kind = cfg.get("kind")
    items, numeric = [], set()
    keep = ("url", "title", "published", "read", "quote")
    if kind == "entities":
        p = R("out", "entities.jsonl")
        if not p.exists():
            fail("FEL: out/entities.jsonl saknas. Kör merge först.")
        for e in read_jsonl(p):
            by_field = OrderedDict()
            for r in e.get("evidence") or []:
                if isinstance(r, dict) and r.get("field") and r["field"] not in IDENTITY and r.get("url"):
                    by_field.setdefault(r["field"], []).append(r)
            for f, rows in by_field.items():
                items.append({"id": f"{e['id']}:{f}", "claim": rows[0].get("claim") or "",
                              "detail": f"{e.get('name')}: {f} = {json.dumps(get_path(e, f), ensure_ascii=False)}",
                              "sources": [{k: r.get(k) for k in keep if k in r} for r in rows]})
        return items, numeric
    p = R("out", "findings.jsonl")
    if not p.exists():
        fail("FEL: out/findings.jsonl saknas. Kör merge först.")
    for f in read_jsonl(p):
        srcs = [{k: s.get(k) for k in keep if k in s} for s in f.get("sources") or []
                if isinstance(s, dict) and s.get("url")]
        if not srcs:
            continue
        items.append({"id": f["id"], "claim": f.get("claim") or "", "detail": f.get("detail") or "", "sources": srcs})
        if f.get("status") in ("VERIFIERAT", "INDIKATION") and has_number(f"{f.get('claim')} {f.get('detail')}"):
            numeric.add(f["id"])
    return items, numeric


def cmd_sample(args):
    cfg = load_cfg()
    if cfg.get("kind") == "claims":
        print("SAMPLE: kind claims behöver ingen sample; verifierarenheterna täcker hela registret.")
        return 0
    rdir = R("out", "qa", f"round{args.round}")
    if list(rdir.glob("verdicts_*.json")) and not args.force:
        fail(f"FEL: {rel(rdir)} har redan verdicts. Välj en ny runda eller kör med --force.")
    items, numeric = sample_items(cfg)
    rpath = resolve(args.report) if args.report else report_path(cfg)
    if args.report and not rpath.exists():
        fail(f"FEL: {args.report} finns inte")
    cited = set(citations(rpath.read_text(encoding="utf-8"))) if rpath.exists() else set()
    cited |= {x.strip() for x in (args.ids or "").split(",") if x.strip()}
    in_a = lambda it: it["id"] in cited or it["id"].split(":")[0] in cited  # noqa: E731
    lvl_a = [it for it in items if in_a(it)]
    lvl_b = [it for it in items if not in_a(it) and it["id"] in numeric]
    rest = [it for it in items if not in_a(it) and it["id"] not in numeric]
    rng = random.Random(args.round)
    k = min(len(rest), math.ceil(len(rest) * qa_cfg(cfg, "sample_pct") / 100))
    lvl_c = rng.sample(rest, k)
    cap = qa_cfg(cfg, "max_items")
    room = float("inf") if cap is None else int(cap)
    chosen, counts = set(), []
    # Fill a, b, c in order until the cap; a level that does not fit whole gets a seeded random subset.
    for name, lvl in (("rapport och valda id", lvl_a), ("siffror", lvl_b), (f"slump {k} av {len(rest)}", lvl_c)):
        take = lvl if len(lvl) <= room else rng.sample(lvl, int(room))
        room -= len(take)
        chosen |= {it["id"] for it in take}
        counts.append(f"{name}: {len(take)}" + (f" ({len(lvl) - len(take)} föll bort vid taket)"
                                                 if len(take) < len(lvl) else ""))
    picked = [it for it in items if it["id"] in chosen]
    groups = OrderedDict()
    for it in picked:
        groups.setdefault(norm_url(it["sources"][0]["url"]), []).append(it)
    size, chunks, cur = max(1, int(qa_cfg(cfg, "chunk_size"))), [], []
    for g in groups.values():
        if cur and len(cur) + len(g) > size:
            chunks.append(cur)
            cur = []
        for it in g:
            if len(cur) >= size:
                chunks.append(cur)
                cur = []
            cur.append(it)
    if cur:
        chunks.append(cur)
    for old in rdir.glob("chunk_*.json"):
        old.unlink()
    paths = []
    for n, ch in enumerate(chunks, 1):
        p = rdir / f"chunk_{n}.json"
        write_json(p, {"round": args.round, "chunk": n, "items": ch})
        paths.append(f"{rel(p)} ({len(ch)})")
    print(f"SAMPLE runda {args.round} (seed {args.round}, tak {cap}): {len(picked)} mål, {len(groups)} URL:er, "
          f"{len(chunks)} chunkar")
    print("NIVÅER: " + "; ".join(counts))
    for p in paths:
        print(p)
    return 0


def id_meta(cfg):
    """id -> (track, unit) for per-track and per-unit tables."""
    meta = {}
    for f in read_jsonl(R("out", "findings.jsonl")):
        meta[f.get("id")] = (f.get("track"), f.get("unit_id"))
    utrack = {u["id"]: track_of(u) for u in (parse_json(R("config", "units.json"), list)[0] or [])
              if isinstance(u, dict) and u.get("id")}
    for e in read_jsonl(R("out", "entities.jsonl")):
        uid = (e.get("unit_ids") or [None])[0]
        meta[e.get("id")] = (utrack.get(uid, uid), uid)
    for c in load_claims():
        if isinstance(c, dict):
            meta[c.get("id")] = (c.get("track"), c.get("track"))
    return meta


def cmd_verdicts(args):
    cfg = load_cfg()
    rounds = sorted((d for d in R("out", "qa").glob("round*") if d.is_dir() and re.fullmatch(r"round\d+", d.name)),
                    key=num) if R("out", "qa").exists() else []
    sampled, latest, problems = OrderedDict(), {}, []
    for rd in rounds:
        for ch in sorted(rd.glob("chunk_*.json"), key=num):
            for it in (parse_json(ch, dict)[0] or {}).get("items", []):
                if isinstance(it, dict):
                    sampled.setdefault(it.get("id"), num(rd))
        for vf in sorted(rd.glob("verdicts_*.json"), key=num):
            st, errs, _, data = load_unit(vf, cfg, None, "verdicts")
            if st != "ok":
                problems.append(f"{rel(vf)}: {short(errs)}")
                continue
            for v in data["verdicts"]:
                latest[v["id"]] = dict(v, round=num(rd), file=rel(vf))
    if not latest and not problems:
        fail("FEL: inga verdict-filer i out/qa/round*/verdicts_*.json")
    thr = qa_cfg(cfg, "pass_rate")
    rate, n_counted = pass_rate([v["verdict"] for v in latest.values()])
    below = thr is not None and rate is not None and rate < thr
    thr_txt = "" if thr is None else f", tröskel {pct(thr)}"
    rp = report_path(cfg)
    vmap = {r.get("id"): r.get("verdict") for r in read_jsonl(R("out", "claims_status.jsonl")) if r.get("verdict")}
    vmap.update({i: v["verdict"] for i, v in latest.items()})
    cited_bad = sorted((t for t in report_ids(cfg) if vmap.get(t) == "HÅLLER_INTE"), key=lambda i: (num(i), i)) \
        if rp.exists() else None
    cnt = Counter(v["verdict"] for v in latest.values())
    missing = sorted((i for i in sampled if i not in latest), key=lambda i: (num(i), i))
    unsampled = [i for i in latest if i not in sampled]
    meta = id_meta(cfg)

    def table(title, key):
        groups = OrderedDict()
        for i, v in latest.items():
            groups.setdefault(key(meta.get(i.split(":")[0], (None, None))) or "okänd", []).append(v["verdict"])
        out = [f"## {title}", "", "| Grupp | n | " + " | ".join(VERDICTS) + " | Pass rate |",
               "|---" * (len(VERDICTS) + 3) + "|"]
        for g in sorted(groups, key=str):
            c = Counter(groups[g])
            out.append(f"| {g} | {len(groups[g])} | " + " | ".join(str(c[v]) for v in VERDICTS) +
                       f" | {pct(pass_rate(groups[g])[0])} |")
        return out + [""]

    md = ["# QA-rapport", "", f"Rundor: {', '.join(str(num(r)) for r in rounds)}. {len(latest)} id med verdict, "
          f"senaste runda vinner. Pass rate räknar HÅLLER av alla utom EJ_LÄSBAR och KRÄVER_MÄNNISKA.", "",
          f"Pass rate: {pct(rate)} ({cnt['HÅLLER']} av {n_counted}){thr_txt}." + (" UNDER TRÖSKEL." if below else ""),
          "" if cited_bad is None else f"\nRapporten {rel(rp)} citerar {len(cited_bad)} id med HÅLLER_INTE: "
                                       f"{', '.join(cited_bad) or 'inga'}.",
          "", "| Verdict | Antal |", "|---|---|"]
    md += [f"| {v} | {cnt[v]} |" for v in VERDICTS] + [""]
    md += table("Per spår", lambda m: m[0]) + table("Per enhet", lambda m: m[1])
    md += ["## HÅLLER_INTE och DELVIS med rättelser", ""]
    bad = [(i, v) for i, v in latest.items() if v["verdict"] in ("HÅLLER_INTE", "DELVIS")]
    md += [f"- {i} [{v['verdict']}] {v.get('finding') or ''} Rättelse: {v.get('correction') or ''}" for i, v in bad] \
        or ["- inga"]
    md += ["", "## Samplade id utan verdict", "", f"- {', '.join(missing)}" if missing else "- inga"]
    if unsampled or problems:
        md += ["", "## Problem", ""] + [f"- ogiltig fil: {p}" for p in problems]
        md += [f"- verdict för id som inte samplats: {', '.join(unsampled)}"] if unsampled else []
    write_text(R("out", "qa", "qa_report.md"), "\n".join(md) + "\n")
    write_json(R("out", "qa", "verdicts.json"), {
        "rounds": [num(r) for r in rounds], "pass_rate": rate, "threshold": thr, "below_threshold": below,
        "report_haller_inte": cited_bad,
        "counts": {v: cnt[v] for v in VERDICTS}, "missing": missing, "unsampled": unsampled, "problems": problems,
        "verdicts": latest})
    print(f"VERDICTS: {len(latest)} id från {len(rounds)} rundor (" + ", ".join(f"{v} {cnt[v]}" for v in VERDICTS) + ")")
    print(f"PASS RATE: {pct(rate)} ({cnt['HÅLLER']} av {n_counted}){thr_txt}" + (" UNDER TRÖSKEL" if below else ""))
    if cited_bad is not None:
        print(f"RAPPORT {rel(rp)}: {len(cited_bad)} citerade id med HÅLLER_INTE" +
              (f": {','.join(cited_bad)}" if cited_bad else ""))
    if bad:
        print("HÅLLER_INTE/DELVIS: " + ", ".join(f"{i} {v['verdict']}" for i, v in bad))
    print(f"SAKNAR VERDICT ({len(missing)}): {','.join(missing)}")
    if unsampled:
        print(f"VARNING: verdict för id som inte samplats: {','.join(unsampled)}")
    for p in problems:
        print(f"OGILTIG (ignorerad): {p}")
    print("SUMMERING: out/qa/verdicts.json, out/qa/qa_report.md")
    return 0


# ---------------------------------------------------------------- report, claims, quotes

def known_ids(cfg):
    known, status, verdict = set(), {}, {}
    for f in read_jsonl(R("out", "findings.jsonl")):
        known.add(f.get("id"))
        status[f.get("id")] = f.get("status")
    if R("out", "sources.csv").exists():
        with R("out", "sources.csv").open(encoding="utf-8", newline="") as fh:
            known.update(r.get("id") for r in csv.DictReader(fh))
    fields = list((cfg.get("fields") or {}).keys())
    for e in read_jsonl(R("out", "entities.jsonl")):
        known.add(e.get("id"))
        known.update(f"{e.get('id')}:{f}" for f in fields + [r.get("field") for r in e.get("evidence") or []
                                                               if isinstance(r, dict) and r.get("field")])
    known.update(c.get("id") for c in load_claims() if isinstance(c, dict))
    for r in read_jsonl(R("out", "claims_status.jsonl")):
        if r.get("verdict"):
            verdict[r.get("id")] = r["verdict"]
    vp = R("out", "qa", "verdicts.json")
    if vp.exists():
        for k, v in ((parse_json(vp, dict)[0] or {}).get("verdicts") or {}).items():
            verdict[k] = v.get("verdict") if isinstance(v, dict) else v
    return known, status, verdict


def sentences(text):
    """(line, sentence) for prose; skips headings, code and table separators; a table row is one unit."""
    blocks, buf, start, in_code = [], [], [0], False

    def flush():
        if buf:
            blocks.append((start[0], " ".join(buf)))
            buf.clear()

    for i, raw in enumerate(text.splitlines(), 1):
        s = raw.strip()
        if s.startswith("```"):
            flush()
            in_code = not in_code
            continue
        if in_code:
            continue
        if not s or re.match(r"^#{1,6}\s", s) or re.fullmatch(r"[-*_]{3,}", s) or s.startswith("<!--"):
            flush()
            continue
        if s.startswith("|"):
            flush()
            if not re.fullmatch(r"\|[\s:|-]*\|?", s):
                blocks.append((i, s))
            continue
        m = re.match(r"^(?:[-*+]|\d+[.)])\s+", s)
        if m:
            flush()
            start[0] = i
            buf.append(s[m.end():])
            continue
        if not buf:
            start[0] = i
        buf.append(s)
    flush()
    out = []
    for ln, block in blocks:
        parts = [block] if block.startswith("|") else re.split(r"(?<=[.!?])\s+(?=[A-ZÅÄÖ0-9\"(])", block)
        out += [(ln, p.strip()) for p in parts if p.strip()]
    return out


def cmd_report(args):
    cfg = load_cfg()
    rcfg = cfg.get("report") or {}
    path = resolve(args.file) if args.file else report_path(cfg)
    if not path.exists():
        fail(f"FEL: {path} finns inte")
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    known, status, verdict = known_ids(cfg)
    errs, warns, n_cites = [], [], 0
    for i, line in enumerate(lines, 1):
        if DASH_RE.search(line):
            errs.append(f"rad {i}: tankstreck (U+2013/U+2014): {clip(line, 70)}")
        if EMOJI_RE.search(line):
            errs.append(f"rad {i}: emoji: {clip(line, 70)}")
        cites = citations(line)
        n_cites += len(cites)
        for t in cites:
            if t.startswith("K"):
                continue
            if t not in known:
                errs.append(f"rad {i}: okänt id {t}")
            elif verdict.get(t) == "HÅLLER_INTE":
                errs.append(f"rad {i}: {t} har HÅLLER_INTE i verifieringen; använd rättelsen eller stryk")
        if args.client:
            left = cites + BARE_ID_RE.findall(strip_cites(line))
            if left:
                errs.append(f"rad {i}: interna id kvar i kundversionen: {', '.join(dict.fromkeys(left))}")
    heads = [m.group(1).strip() for m in re.finditer(r"^#{1,6}\s+(.+)$", text, re.MULTILINE)]
    sections, pos = rcfg.get("sections") or [], 0
    for sec in sections:
        idx = next((j for j in range(pos, len(heads)) if sec.lower() in heads[j].lower()), None)
        if idx is not None:
            pos = idx + 1
        elif any(sec.lower() in h.lower() for h in heads):
            errs.append(f"sektionen {sec!r} står i fel ordning (ordning: {', '.join(sections)})")
        else:
            errs.append(f"sektionen {sec!r} saknas")
    max_words = rcfg.get("max_words") or (cfg.get("deliverable") or {}).get("max_words")
    words = [t for t in strip_cites(re.sub(r"<!--.*?-->", " ", text, flags=re.S)).split() if re.search(r"\w", t)]
    if max_words and len(words) > max_words:
        errs.append(f"{len(words)} ord, max {max_words}")
    if not args.client:
        for ln, s in sentences(text):
            ids = citations(s)
            if any(status.get(t) == "HYPOTES" for t in ids) and not HEDGE_RE.search(s):
                warns.append(f"rad {ln}: citerar HYPOTES som fakta; skriv bedömning, antagande, hypotes eller "
                             f"vår tolkning: {clip(s)}")
            if not ids and has_number(s):
                (errs if rcfg.get("strict_numbers") else warns).append(f"rad {ln}: siffra utan citat: {clip(s)}")
    print(f"REPORT {rel(path)}{' (kundversion)' if args.client else ''}: {len(words)} ord"
          f"{f' (max {max_words})' if max_words else ''}, {n_cites} citerade id, {len(sections)} sektioner krävs")
    if errs:
        print(f"FEL ({len(errs)}):")
        print("\n".join(f"- {e}" for e in errs))
    if warns:
        print(f"VARNING ({len(warns)}):")
        print("\n".join(f"- {w}" for w in warns))
    print("SUMMERING: " + ("FEL" if errs else "OK") + f", {len(errs)} fel, {len(warns)} varningar")
    return 1 if errs else 0


def cmd_claims(args):
    load_cfg()
    claims = [c for c in load_claims() if isinstance(c, dict)]
    if not claims:
        fail("FEL: config/claims.json saknas eller är tom")
    texts = []
    for s in args.source:
        p = resolve(s)
        if not p.exists():
            fail(f"FEL: {s} finns inte")
        texts.append(qnorm(p.read_text(encoding="utf-8", errors="replace"), args.ci))
    missing, no_quote = [], []
    for c in claims:
        q = c.get("quote")
        if not isinstance(q, str) or not q.strip():
            no_quote.append(str(c.get("id")))
        elif not any(qnorm(q, args.ci) in t for t in texts):
            missing.append(c)
            print(f"SAKNAS {c.get('id')}: \"{clip(q)}\"")
    if no_quote:
        print(f"VARNING: utan quote: {','.join(no_quote)}")
    print(f"SUMMERING: {len(claims) - len(no_quote)} citat, {len(claims) - len(no_quote) - len(missing)} hittade "
          f"ordagrant, {len(missing)} saknas")
    return 1 if missing else 0


def cmd_quotes(args):
    cfg = load_cfg()
    cdir = resolve(args.corpus)
    index = load_config_json(cdir / "index.json", dict)
    imap = {norm_url(u): cdir / p for u, p in index.items()}
    targets = []
    if R("out", "findings.jsonl").exists():
        targets = [(f.get("id"), f) for f in read_jsonl(R("out", "findings.jsonl"))]
    else:
        for u in load_units():
            for rnd in (1, 2):
                data = parse_json(raw_path(u["id"], rnd), dict)[0] if raw_path(u["id"], rnd).exists() else None
                for i, f in enumerate((data or {}).get("findings") or [], 1):
                    if isinstance(f, dict):
                        targets.append((f"{raw_path(u['id'], rnd).name} fynd {i}", f))
    cache, n_ok, n_out, misses, absent = {}, 0, 0, [], []
    for fid, f in targets:
        for s in f.get("sources") or []:
            if not isinstance(s, dict) or not str(s.get("quote") or "").strip() or not s.get("url"):
                continue
            k = norm_url(s["url"])
            if k not in imap:
                n_out += 1
                continue
            if k not in cache:
                p = imap[k]
                cache[k] = qnorm(p.read_text(encoding="utf-8", errors="replace"), args.ci) if p.exists() else None
                if cache[k] is None:
                    absent.append(rel(p))
            if cache[k] is not None and qnorm(s["quote"], args.ci) in cache[k]:
                n_ok += 1
            elif cache[k] is not None:
                misses.append(f"MISS {fid} {s['url']}: \"{clip(s['quote'])}\"")
    for m in misses:
        print(m)
    for a in dict.fromkeys(absent):
        print(f"FEL: textfilen {a} saknas")
    print(f"SUMMERING: {n_ok + len(misses)} citat mot korpus, {n_ok} ordagranna, {len(misses)} missar, "
          f"{n_out} citat med källa utanför korpus")
    return 1 if misses or absent else 0


# ---------------------------------------------------------------- estimate

def cmd_estimate(args):
    cfg = load_cfg()
    n = args.units
    flags = (("--tokens-per-unit", args.tokens_per_unit), ("--minutes-per-unit", args.minutes_per_unit),
             ("--searches-per-unit", args.searches_per_unit))
    miss = [f for f, v in flags if v is None]
    p = resolve(args.pilot or "out/pilot.json")
    if args.pilot or (miss and p.exists()):
        if not p.exists():
            fail(f"FEL: {rel(p)} finns inte. {PILOT_HELP}")
        rows = [r for r in load_config_json(p, list) if isinstance(r, dict)]

        def col(k):
            xs = [float(r[k]) for r in rows if isinstance(r.get(k), (int, float)) and not isinstance(r.get(k), bool)]
            return xs or fail(f"FEL: {rel(p)} saknar värden för {k}. {PILOT_HELP}")

        tok, mins, srch = col("tokens"), col("minutes"), col("searches")
        basis = f"pilot: {len(rows)} enheter i {rel(p)}"
    elif miss:
        fail(f"FEL: ingen pilot och saknade flaggor ({', '.join(miss)}). {PILOT_HELP}")
    else:
        tok, mins, srch = [args.tokens_per_unit], [args.minutes_per_unit], [args.searches_per_unit]
        basis = "antaganden från flaggor"

    def p90(xs):
        s = sorted(xs)
        return s[max(0, math.ceil(0.9 * len(s)) - 1)]

    mean = lambda xs: sum(xs) / len(xs)  # noqa: E731
    par, cap = budget(cfg, "parallel"), budget(cfg, "search_cap")
    waves = math.ceil(n / par)
    research = n * mean(tok)
    total = research * (1 + args.overhead)
    searches = n * mean(srch)
    wall = waves * p90(mins) + 20
    print(f"ESTIMAT för {n} enheter ({basis})")
    print(f"Per enhet: tokens snitt {fmt(mean(tok))} (p90 {fmt(p90(tok))}), minuter snitt {mean(mins):.0f} "
          f"(p90 {p90(mins):.0f}), sökningar snitt {mean(srch):.1f} (p90 {p90(srch):.0f})")
    print(f"Vågor: {waves} (parallel {par})")
    print(f"Tokens: forskning {fmt(research)}, totalt {fmt(total)} med {args.overhead * 100:.0f} % för QA och syntes")
    print(f"Sökningar: {fmt(searches)} mot search_cap {cap}")
    if searches > cap:
        print(f"VARNING: {fmt(searches)} sökningar överskrider taket {cap} (CLAUDE_CODE_MAX_WEB_SEARCHES_PER_SESSION). "
              f"Sätt searches_per_unit till högst {math.floor(0.9 * cap / n)} (floor(0,9 x {cap} / {n})) "
              f"eller höj taket.")
    print(f"Väggtid: {waves} vågor x {p90(mins):.0f} min (p90) + 20 min QA och syntes = {wall:.0f} min")
    prices, models = cfg.get("prices"), cfg.get("models") or {}
    if not isinstance(prices, dict) or not prices:
        print("USD: priser saknas (lägg till \"prices\": {modellalias: USD per miljon tokens} i swarm.json)")
    else:
        pr = prices.get(models.get("research"))
        ps = prices.get(models.get("synth"), pr)
        if pr is None:
            print(f"USD: pris saknas för research-modellen {models.get('research')!r}")
        else:
            usd = research / 1e6 * pr + (total - research) / 1e6 * ps
            print(f"USD: cirka {usd:,.0f} (forskning {models.get('research')} {pr}/M, QA och syntes "
                  f"{models.get('synth')} {ps}/M)".replace(",", " "))
    return 0


# ---------------------------------------------------------------- score

def load_weights(fields):
    p = R("config", "weights.json")
    if not p.exists():
        fail("FEL: config/weights.json saknas")
    w = load_config_json(p, dict)
    rules, errs = w.get("rules"), []
    if not isinstance(rules, list) or not rules:
        fail("FEL: config/weights.json: rules saknas eller är tom")
    names = Counter(r.get("name") for r in rules if isinstance(r, dict))
    for i, r in enumerate(rules, 1):
        if not isinstance(r, dict):
            errs.append(f"regel {i}: inte ett objekt")
            continue
        where = f"regel {r.get('name') or i}"
        if not r.get("name") or names[r.get("name")] > 1:
            errs.append(f"{where}: namn saknas eller är inte unikt")
        if r.get("field") not in fields:
            errs.append(f"{where}: fältet {r.get('field')!r} finns inte i config.fields")
        if r.get("op") not in SCORE_OPS:
            errs.append(f"{where}: op {r.get('op')!r}, välj {', '.join(SCORE_OPS)}")
        if r.get("op") in ("eq", "in", "gte", "lte") and "value" not in r:
            errs.append(f"{where}: op {r['op']} kräver value")
        if r.get("op") == "in" and not isinstance(r.get("value"), list):
            errs.append(f"{where}: op in kräver en lista i value")
        if r.get("op") in ("gte", "lte") and not isinstance(r.get("value"), (int, float)):
            errs.append(f"{where}: op {r['op']} kräver ett tal i value")
        if not isinstance(r.get("points"), (int, float)) or isinstance(r.get("points"), bool):
            errs.append(f"{where}: points ska vara ett tal")
    if errs:
        fail("FEL: config/weights.json:\n" + "\n".join(f"- {e}" for e in errs))
    return rules, w.get("shortlist") or {}


def rule_hit(r, v):
    op = r["op"]
    if is_null(v):
        return False
    vals = v if isinstance(v, list) else [v]
    if op == "true":
        return v is True
    if op == "false":
        return v is False
    if op == "notnull":
        return True
    if op == "eq":
        return any(same(x, r["value"]) for x in vals)
    if op == "in":
        return any(same(x, y) for x in vals for y in r["value"])
    nums = [x for x in vals if isinstance(x, (int, float)) and not isinstance(x, bool)]
    return any(x >= r["value"] if op == "gte" else x <= r["value"] for x in nums)


def cmd_score(args):
    cfg = load_cfg()
    fields = cfg.get("fields") or {}
    rules, sl = load_weights(fields)
    if not R("out", "entities.jsonl").exists():
        fail("FEL: out/entities.jsonl saknas. Kör merge först.")
    ents = read_jsonl(R("out", "entities.jsonl"))
    verdicts = {}
    vp = R("out", "qa", "verdicts.json")
    if vp.exists():
        verdicts = (parse_json(vp, dict)[0] or {}).get("verdicts") or {}
    if args.final and not verdicts:
        fail("FEL: --final kräver out/qa/verdicts.json. Kör verdicts först.")
    possible = sum(r["points"] for r in rules if r["points"] > 0)
    rule_fields = list(dict.fromkeys(r["field"] for r in rules))
    rows = []
    for e in ents:
        nulled = []
        if args.final:
            for f in rule_fields:
                vs = [v.get("verdict") for k, v in verdicts.items() if isinstance(v, dict) and k == f"{e['id']}:{f}"]
                if "HÅLLER_INTE" in vs and "HÅLLER" not in vs:
                    nulled.append(f)
        value = lambda f: None if f in nulled else get_path(e, f)  # noqa: E731
        hits = [r for r in rules if rule_hit(r, value(r["field"]))]
        points = sum(r["points"] for r in hits)
        unknown = [f for f in rule_fields if is_null(value(f))]
        rows.append({"id": e["id"], "name": e.get("name"), "score": round(points / possible * 100) if possible else 0,
                     "points": points, "max_points": possible,
                     "unknown_share": round(len(unknown) / len(rule_fields), 2), "hits": [r["name"] for r in hits],
                     "unknown": unknown, "nulled_by_qa": nulled,
                     "verified": any(k.split(":")[0] == e["id"] for k in verdicts),
                     "stage": "final" if args.final else "prelim"})
    rows.sort(key=lambda r: (-r["points"], num(r["id"])))
    by_id = {r["id"]: r for r in rows}
    always = sl.get("always_include") or []
    forced, warns = [], []
    for name in always:
        hit = [e["id"] for e in ents if matches_entity(name, e)]
        if not hit:
            warns.append(f"always_include {name!r} matchar ingen entitet")
        forced += [h for h in hit if h not in forced]
    if args.final:
        prev = parse_json(R("out", "shortlist.json"), dict)[0] if R("out", "shortlist.json").exists() else None
        if not prev:
            fail("FEL: --final kräver en prelim-shortlist i out/shortlist.json. Kör score utan --final först.")
        base = prev.get("prelim_ids") or [x.get("id") for x in prev.get("entries") or []]
        warns += [f"{i} från prelim-listan finns inte längre i entities.jsonl" for i in base if i not in by_id]
        chosen = [i for i in base if i in by_id] + [i for i in forced if i not in base]
        prelim_ids = base
    else:
        min_points, size = sl.get("min_points", 0), int(sl.get("size", 12))
        chosen = [r["id"] for r in rows if r["points"] >= min_points][:size]
        chosen += [i for i in forced if i not in chosen]
        prelim_ids = chosen
    entries = sorted((by_id[i] for i in chosen), key=lambda r: (-r["points"], num(r["id"])))
    entries = [dict(r, rank=n, always_include=r["id"] in forced) for n, r in enumerate(entries, 1)]
    write_jsonl(R("out", "scores.jsonl"), rows)
    write_json(R("out", "shortlist.json"), {"stage": "final" if args.final else "prelim", "size": sl.get("size", 12),
                                            "min_points": sl.get("min_points", 0), "prelim_ids": prelim_ids,
                                            "entries": entries})
    print(f"SCORE {'final' if args.final else 'prelim'}: {len(rows)} entiteter, {len(rules)} regler, "
          f"max {possible} poäng" + (f", {sum(len(r['nulled_by_qa']) for r in rows)} fält nollade av QA"
                                     if args.final else ""))
    for r in entries:
        print(f"{r['rank']:3}. {r['id']} {r['name']}: {r['score']} ({r['points']} p), okänt {pct(r['unknown_share'])}"
              + (" [always_include]" if r["always_include"] else ""))
    unverified = [f"{by_id[i]['name']} ({i})" for i in forced if not by_id[i]["verified"]]
    if unverified:
        print(f"ALWAYS_INCLUDE UTAN VERIFIERING: {', '.join(unverified)}")
    for w in warns:
        print(f"VARNING: {w}")
    print(f"SUMMERING: out/scores.jsonl, out/shortlist.json ({'final' if args.final else 'prelim'}, "
          f"{len(entries)} poster)")
    return 0


# ---------------------------------------------------------------- init

def cmd_init(args):
    tpl = SCRIPT.parent.parent / "templates"
    if not tpl.is_dir():
        fail(f"FEL: {tpl} saknas. Kör init från skillens scripts-mapp "
             f"(skills/alster-research/scripts/swarm.py), inte från ett projekts kopia.")
    dest = Path(args.dir).resolve()
    units_src = f"config/units.{args.kind}.json"
    if not (tpl / units_src).is_file():
        units_src = "config/units.json"
    files = [("CLAUDE.md", "CLAUDE.md"), ("LOGG.md", "LOGG.md"), ("gitignore", ".gitignore"),
             ("config/context.md", "config/context.md"), (units_src, "config/units.json"),
             (f"config/swarm.{args.kind}.json", "config/swarm.json")]
    if args.kind == "claims":
        files.append(("config/claims.json", "config/claims.json"))
    if args.kind == "entities" and (tpl / "config" / "weights.json").is_file():
        files.append(("config/weights.json", "config/weights.json"))
    agents = sorted(p for p in (tpl / "agents").rglob("*") if p.is_file() and p.name != ".DS_Store") \
        if (tpl / "agents").is_dir() else []
    files += [(p.relative_to(tpl).as_posix(),) * 2 for p in agents]
    subs = {"{{NAME}}": args.name, "{{DATE}}": date.today().isoformat(), "{{KIND}}": args.kind}
    copied, skipped, missing = 0, 0, [] if agents else ["templates/agents/"]
    scripts = [(None, "scripts/swarm.py")]
    if (SCRIPT.parent / "swarm_api.py").is_file():  # the full variant's runner travels with the project
        scripts.append(("../scripts/swarm_api.py", "scripts/swarm_api.py"))
    for src_rel, dst_rel in files + scripts:
        src = SCRIPT if src_rel is None else (tpl / src_rel).resolve()
        dst = dest / dst_rel
        if not src.is_file():
            missing.append(f"templates/{src_rel}")
            print(f"SAKNAS I MALLARNA: templates/{src_rel}")
            continue
        if dst.exists():
            skipped += 1
            print(f"HOPPADE ÖVER {dst_rel} (finns redan)")
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src_rel is None or dst_rel.startswith("scripts/"):
            shutil.copyfile(src, dst)
            dst.chmod(0o755)
        else:
            try:
                text = src.read_text(encoding="utf-8")
                for k, v in subs.items():
                    text = text.replace(k, v)
                dst.write_text(text, encoding="utf-8")
            except UnicodeDecodeError:
                shutil.copyfile(src, dst)
        copied += 1
        print(f"KOPIERADE {dst_rel}")
    for d in ["input", "out/raw"] + (["corpus"] if args.kind == "corpus" else []):
        (dest / d).mkdir(parents=True, exist_ok=True)
    print(f"SUMMERING: init {dest} (kind {args.kind}, namn {args.name}): {copied} kopierade, {skipped} hoppade över, "
          f"{len(missing)} saknas i mallarna")
    print("NÄSTA: fyll i config/swarm.json, config/context.md och config/units.json, kör sedan "
          "python3 scripts/swarm.py units")
    return 1 if missing else 0


# ---------------------------------------------------------------- cli

def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", default=argparse.SUPPRESS, help="projektroten (default: skriptets föräldermapp)")
    ap = argparse.ArgumentParser(prog="swarm.py", description="Deterministiska lagret i en Alster-swarm.")
    ap.add_argument("--root", default=None, help="projektroten (default: skriptets föräldermapp)")
    sub = ap.add_subparsers(dest="cmd")
    sub.required = True
    p = sub.add_parser("init", parents=[common], help="nytt projekt från mallarna")
    p.add_argument("dir")
    p.add_argument("--kind", required=True, choices=KINDS)
    p.add_argument("--name", required=True)
    sub.add_parser("units", parents=[common], help="kontrollera units.json (och claims.json)")
    p = sub.add_parser("check", parents=[common], help="validera en enhets- eller verdict-fil")
    p.add_argument("file")
    sub.add_parser("status", parents=[common], help="en rad per enhet")
    p = sub.add_parser("mark", parents=[common], help="ett försök per enhet innan en våg")
    p.add_argument("ids")
    sub.add_parser("pending", parents=[common], help="nästa våg och GIVEN_UP")
    sub.add_parser("merge", parents=[common], help="slå ihop out/raw")
    p = sub.add_parser("sample", parents=[common], help="verifieringsmål för en QA-runda")
    p.add_argument("--round", type=int, required=True)
    p.add_argument("--report", help="rapport vars citerade id tas med först (default: config.report.path)")
    p.add_argument("--ids", default="", help="kommaseparerade id som tas med som rapportens, t.ex. en shortlist")
    p.add_argument("--force", action="store_true")
    sub.add_parser("verdicts", parents=[common], help="slå ihop QA-rundornas verdicts")
    p = sub.add_parser("claims", parents=[common], help="claims-citat ordagrant mot materialet")
    p.add_argument("--source", action="append", required=True)
    p.add_argument("--ci", action="store_true")
    p = sub.add_parser("quotes", parents=[common], help="citat ordagrant mot korpus")
    p.add_argument("--corpus", default="corpus")
    p.add_argument("--ci", action="store_true")
    p = sub.add_parser("report", parents=[common], help="kontrollera en rapport")
    p.add_argument("file", nargs="?")
    p.add_argument("--client", action="store_true")
    p = sub.add_parser("estimate", parents=[common], help="tokens, sökningar, vågor och väggtid")
    p.add_argument("--units", type=int, required=True)
    p.add_argument("--pilot")
    p.add_argument("--overhead", type=float, default=0.5)
    p.add_argument("--tokens-per-unit", type=float)
    p.add_argument("--minutes-per-unit", type=float)
    p.add_argument("--searches-per-unit", type=float)
    p = sub.add_parser("score", parents=[common], help="poäng och shortlist för kind entities")
    p.add_argument("--final", action="store_true")
    return ap


COMMANDS = {"init": cmd_init, "units": cmd_units, "check": cmd_check, "status": cmd_status, "mark": cmd_mark,
            "pending": cmd_pending, "merge": cmd_merge, "sample": cmd_sample, "verdicts": cmd_verdicts,
            "claims": cmd_claims, "quotes": cmd_quotes, "report": cmd_report, "estimate": cmd_estimate,
            "score": cmd_score}


def main(argv=None):
    global ROOT
    args = build_parser().parse_args(argv)
    ROOT = Path(args.root).resolve() if getattr(args, "root", None) else DEFAULT_ROOT
    return COMMANDS[args.cmd](args) or 0


if __name__ == "__main__":
    sys.exit(main())
