# Orchestration

## Variant Lätt: subagents in this session

The main session is the orchestrator. It runs `swarm.py`, spawns agents, reads summaries and decides. It does no research itself, apart from checking the two or three claims the conclusion rests on at the end, and it does not read `out/raw/` in bulk.

**Spawning.** Agent tool, `subagent_type: general-purpose`, `model` set to an alias per role, `run_in_background: true`, every Agent call of a wave in one message. The prompt is the Ramar block from SKILL.md, filled in with absolute paths. General-purpose agents have Bash, Glob and Edit, so they can run `swarm.py check` on their own file and list folders instead of guessing file names.

**Why not `.claude/agents/`.** Project agents load only when the session starts in that folder, and only if the files existed at session start. In most of the observed runs the session started one folder up, or the files were written during the session, and no agent file loaded. Agents whose `tools:` line left out Bash, Glob and Edit could not validate their JSON, made hundreds of failed reads guessing file names and rewrote whole files after 47 failed edits. Inline `mcpServers` in agent frontmatter did not load in the desktop app either. Role files in `agents/`, read by a general-purpose agent, work wherever the session started.

**One orchestrator session.** Do not chain sessions. A session the app continued on its own could not start the next one, and one handoff waited 57 minutes for a click. The only reason to run in a new session is a raised search cap, which applies at session start.

**Waves.** At most `budgets.parallel` agents at once, default 8. The Claude Code limit is 20 concurrent subagents (`CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS`), but 20 fetch-heavy agents at once tripped the WebFetch domain check ("the safety check for domain ... is rate-limited"): 139 errors, and one chunk went 73 of 73 unreadable in a minute. It passed at 96 % when rerun alone.

**Talking to running agents.** SendMessage is cheap and useful for passing a lead one agent found to the agent that needs it, or for one correction of a brief mid-run. When independence matters (a v2 lens must not inherit v1's view), start a new agent. Long-lived agents kept alive with dozens of continuations used almost all tokens in one run; fresh agents per task are cheaper.

**No depth.** Agents do not spawn agents. The one agent in the observed runs that delegated to five sub-agents never wrote its own file; the orchestrator had to stop it and rebuild the result from fragments.

## Platform limits

Check these in the preflight, not mid-run. All of them were discovered mid-run at least once.

| Limit | Default | Symptom | Do |
| --- | --- | --- | --- |
| WebSearch per session, shared by every agent | 200, `CLAUDE_CODE_MAX_WEB_SEARCHES_PER_SESSION` | "200 of 200" after the first wave; late units thin | Per-unit cap `floor(0.9 x cap / units)`. Fetch known domains directly. If the run needs more, the requester sets the variable under `env` in their settings and opens the session for the run, or the run goes to variant Full. Never edit settings yourself. The message when it runs out: "this session has used its web search budget (N of M WebSearch calls)" |
| Concurrent subagents | 20, `CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS` | Queued agents | Waves of `budgets.parallel` |
| WebFetch domain check | Rate limited per network | "safety check ... rate-limited", everything unreadable | At most 8 fetch-heavy agents at once; rerun the affected chunk alone |
| WebFetch output | Processed markdown | No raw HTML, headers or page source; agents improvise with curl | A polite deterministic fetch script when raw HTML matters; never to get around a block |
| Unreachable sources | web.archive.org, many 403 and 429 (analyst firms, traffic tools, social platforms logged out) | "ej läsbar" | Report it as EJ_LÄSBAR; never count it as a failed claim; never spoof a user agent |
| Auto mode | Denies some commands (settings edits, some browser calls, some git and rm) | Blocked step | Do the step another way or tell the requester; never work around a denial |
| Plan usage | The subscription | Run stops mid-way | Check usage before a large run if a usage tool exists; if it runs out, pause and wait for the requester |
| Main session context | Compacts when long | Decisions lost after compaction | Thin orchestrator, results in files, decisions in `LOGG.md` |
| Workflow results | Truncated around 100 000 characters in the notification | Missing results | Agents write files; read files or the journal |

## Models

| Role | Default | Why |
| --- | --- | --- |
| Researcher, verifier, mapper | `sonnet` | Judgement at volume |
| Skeptic, track synthesis, writer | `opus` | Reasoning over many findings |
| Bulk and mechanical items | `haiku` | Translation, extraction, classification at a fraction of the cost |
| Orchestrator | The session model | |

Use what the requester names. Few, hard units can run on `opus`. Slowness is rarely the model: in the slowest run the causes were the search cap, wide units and a chain of sessions. The Agent tool takes aliases; never guess a full model ID (outdated IDs were written into one `.env`). `swarm_api.py` maps the same aliases to current IDs.

## Cost and time, observed

| Run | Engine | Size | Result |
| --- | --- | --- | --- |
| Förstudie | API, Opus, server-side search and fetch, cached context | 52 cells, concurrency 8 | 48 USD, 0.72 to 1.30 USD per cell, 21 minutes for 49 cells, 1 h 28 min from paste to report |
| Customer relationship study | Subagents | 36 cells plus QA and synthesis, 94 agents | About 11 M tokens (Sonnet 7.4 M, Opus 3.6 M), 755 searches, 1 h 32 min to first report |
| Market and channel study | Subagents with browser servers | 10 wide briefs plus verification | 4 h 20 min wall time, search cap hit mid-run |
| Concept validation | Subagents | 11 lenses including 3 skeptics | About 28 minutes |
| Site audit for a meeting | Subagents | 6 sites plus one synthesis | 9 minutes |
| Trend mapping | API, Sonnet | 3-cell pilot of 100 | 0.41 to 0.72 USD per cell, projected 60 USD; never run |
| Page rebuild | Workflow, Sonnet | 112 page agents | 13.4 M tokens, 24 minutes |
| Translation | Workflow, Haiku | 325 items | Zero failures, about 1/30 of the Sonnet cost |

A researcher takes 12 to 35 minutes; a unit twice as wide takes 60 to 70. Estimate from the pilot with `swarm.py estimate`, never from a guess: one review estimated at 15 to 25 minutes took 62.

## Workflow variant

Use it for many uniform units with a fixed return schema, several steps per unit, or a hard concurrency limit, and only when the person asked for a swarm or for agents in their own words. Load the workflow-authoring skill before writing the script.

- Run a pilot of two to five units through the same script first.
- Give every agent a return schema, and have it run its own validator before it returns.
- Pair each lens or unit with a skeptic that tries to refute every finding. In one site review, four lenses and four skeptics (8 agents, 62 minutes) gave 64 findings: 53 held, 9 were refuted, 2 stayed unsure, and one of the held findings was a product gap the site promised.
- Write results to files as well as returning them, so a stopped run can resume from disk.
- Set the model per stage; unset, agents inherit the session model.

Shape of the lens-and-skeptic pipeline (prompts shortened):

```js
export const meta = {
  name: 'granska-<namn>',
  description: 'Oberoende linser med en skeptiker per lins',
  phases: [{ title: 'Granska' }, { title: 'Verifiera' }],
}
const BAS = `Kontext, vad som får läsas, vad som aldrig får ändras. Svenska. Varje fynd: exakt citat, plats, problem, belägg, förslag.`
const LINSER = [{ key: 'siffror', prompt: `${BAS}\nDin lins: ...` } /* , ... */]
const FYND = { type: 'object', properties: { findings: { type: 'array', items: { type: 'object',
  properties: { id: { type: 'string' }, quote: { type: 'string' }, problem: { type: 'string' }, evidence: { type: 'string' } },
  required: ['id', 'quote', 'problem', 'evidence'] } } }, required: ['findings'] }
const DOMAR = { type: 'object', properties: { verdicts: { type: 'array', items: { type: 'object',
  properties: { id: { type: 'string' }, verdict: { type: 'string', enum: ['confirmed', 'refuted', 'uncertain'] }, reasoning: { type: 'string' } },
  required: ['id', 'verdict', 'reasoning'] } } }, required: ['verdicts'] }

const res = await pipeline(
  LINSER,
  (l) => agent(l.prompt, { label: `granska:${l.key}`, phase: 'Granska', schema: FYND }),
  async (r, l) => {
    const fynd = (r && r.findings) || []
    if (!fynd.length) return { lins: l.key, findings: [], verdicts: [] }
    const v = await agent(`${BAS}\nDu är en oberoende skeptiker. Försök MOTBEVISA varje fynd mot källan.\n${JSON.stringify(fynd)}`,
      { label: `verifiera:${l.key}`, phase: 'Verifiera', schema: DOMAR })
    return { lins: l.key, findings: fynd, verdicts: (v && v.verdicts) || [] }
  },
)
return res.filter(Boolean)
```

## Variant Full: swarm_api.py

Full runs the same swarm with the research units and the verification chunks going through the Claude API instead of Agent calls. Use it when the requester asks for it or says they have a key; never because a key happens to sit in a `.env`. Requesters have asked more than once why a run spent API money when the session could do it, so the plan card says Full and shows the USD estimate.

**Setup, once per project** (the requester runs the login; never print or ask for a key in chat):

```bash
python3 -m venv .venv && .venv/bin/pip install -U anthropic
```

```bash
ant auth login   # or ANTHROPIC_API_KEY in the environment or in the project's .env
```

**Commands,** run from the project root with `.venv/bin/python3`:

| Command | What it does |
| --- | --- |
| `scripts/swarm_api.py probe` | Checks the login, the model and which web tool versions the model accepts (count_tokens, free) |
| `scripts/swarm_api.py run [--only a,b] [--dry]` | One API call per unit without a valid file, at most `budgets.parallel` at once, server-side web search and fetch with `max_uses` from the budgets. Writes `out/raw/<unit>.json` |
| `scripts/swarm_api.py run --round 2 --only a,b --extra "Leta motbevis..."` | A counter-evidence or gap round into `<unit>.r2.json` |
| `scripts/swarm_api.py verify --round N` | One call per QA chunk into `out/qa/round<N>/verdicts_<k>.json` |
| `scripts/swarm_api.py cost` | Tokens, searches and USD per stage from `out/run_log.jsonl` |

Then `swarm.py status`, `merge`, `sample`, `verdicts` and `report` exactly as in Lätt. Kind `corpus` reads local files and runs in Lätt only.

**What the runner does that subagents cannot:**

- **Sources checked against the API's own results.** A quote counts as read only if it appears in a page the call fetched (or in code output); a URL the call never saw is dropped; VERIFIERAT without a confirmed quote becomes INDIKATION, an entity field whose evidence was dropped becomes null, a verdict without a confirmed quote becomes OKÄNT. `fetched` and `searches` are overwritten with what actually happened. A fetched PDF counts as read, but its quote cannot be matched by machine and is counted in the notes.
- **No shared search cap.** Each unit has its own `max_uses`.
- **Resumable and unattended.** Units with a valid file are skipped; `--force` reruns.
- **A cost log** per call: stage, model, stop reason, input, output, cache read and write, searches, fetches, request id.

**How it calls the API:** streaming, adaptive thinking, `output_config.effort` (`api.effort_research` high, `api.effort_verify` medium), the system prompt (role file, context, config excerpt) cached, `max_tokens` 32 000 because thinking counts, server-side refusal fallback (`fallbacks: "default"`) on Opus and Sonnet, `pause_turn` continued with the container up to six times, retries with backoff on 408, 409, 429, 5xx and overload. Model aliases map to `claude-opus-5-5`, `claude-sonnet-5-5` and `claude-haiku-5-5`; web tools are probed newest first (`web_search_20260318`, `web_fetch_20260318`). Check the claude-api skill when a model or tool version changes.

**Failures are failures.** An answer cut at `max_tokens`, a refusal, a turn still paused, or no JSON in the answer writes no unit file; a file that fails `check` goes to `out/raw/failed/`. `swarm.py status` shows them as missing, and `run` picks them up again. Notes per unit (sources dropped, quotes not confirmed, downgrades) are in `out/raw/_meta/`.

**Config,** optional, in `config/swarm.json`:

```json
"api": {"effort_research": "high", "effort_verify": "medium", "max_tokens": 32000,
        "max_content_tokens": 60000, "max_continuations": 6, "prices": {}}
```

`api.prices` overrides the built-in USD per million tokens (input, output, cache read) per model ID.

## No agents: a pipeline

When the question is answered by collection and rules (crawl a site, read a register, run typed checks), build a deterministic pipeline: one script per step, a stop with a summary for the requester between steps, a request log and a read-only browser context that blocks anything but GET when a live site is involved, and planted known answers to prove the checks bite. One such pipeline matched 1 795 of 1 795 rule checks against the browser and later fed two swarms with its data.
