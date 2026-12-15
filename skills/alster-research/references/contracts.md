# Contracts: files, schemas, statuses and the script

Every swarm writes the same files in the same shapes, so one script can validate, merge, sample, score and check them. Agents never invent a format; they fill these. Field names are English, values and prose are in the deliverable language.

## Project layout

```
<name>-swarm/
  CLAUDE.md               orchestrator rules and run plan (agents do not follow it)
  LOGG.md                 decisions, deviations from the order, patches, "Ändringar jag gjorde själv"
  config/swarm.json       the run: kind, question, recipient, deliverable, models, budgets, fields, QA, report
  config/context.md       premises, hypotheses H1..Hn, "Fastställt", the client's own words
  config/units.json       the work units, each self-contained
  config/claims.json      kind claims: the claim register
  config/weights.json     kind entities: scoring rules and shortlist
  config/corrections.json kind entities, optional: corrections and exclusions that always win
  agents/<role>.md        role instructions (not .claude/agents, see orchestration.md)
  input/                  client material; never edited. input/prior/ holds an earlier report for synthesis only
  corpus/                 kind corpus: extracted text plus corpus/index.json
  out/raw/<unit>.json     one file per unit, written by the unit's own agent
  out/raw/<unit>.r2.json  second round of a unit (gap fill or counter-evidence)
  out/attempts.json       attempts per unit (mark)
  out/pilot.json          pilot measurements for estimate
  out/findings.jsonl      merged findings with F-ids               (kinds findings, corpus)
  out/entities.jsonl      merged entities with E-ids               (kind entities)
  out/excluded.jsonl      entities excluded by corrections         (kind entities)
  out/conflicts.json      same field, different values             (kind entities)
  out/scores.jsonl, out/shortlist.json                             (kind entities, score)
  out/claims_status.jsonl latest verdict per claim C-id            (kind claims)
  out/sources.csv         every cited URL once, with S-id
  out/matrix.md           hypothesis matrix
  out/gaps.md             premise breaks, not found, unreadable, units to rerun, questions
  out/digests/<track>.md  findings per track, input to track synthesis
  out/qa/round<N>/chunk_<k>.json, verdicts_<k>.json, out/qa/verdicts.json, out/qa/qa_report.md
  out/qa/citecheck.md     cite checker output
  out/synth/<track>.md, out/synth/utkast.md, out/synth/skeptic.md, out/synth/changes.md
  out/<report.path>, out/leverans/
  scripts/swarm.py        copied from the skill by init
  scripts/swarm_api.py    variant Full: runs units and QA chunks through the Claude API
  out/run_log.jsonl       variant Full: one row per API call
  out/raw/_meta/, out/raw/failed/   variant Full: notes per unit, files that failed check
```

Kinds: `findings` (open questions and hypotheses), `entities` (map every X of a type), `claims` (verify a given set of claims), `corpus` (lenses over a fixed local corpus; the findings shape plus quote checks against the corpus). Bulk production has no fixed shape here: define the item schema in the order and validate it with a small script of its own.

A new premise (a v2 with a different thesis) is a new project made with `init`, with the earlier report in `input/prior/`. Only the synthesis and the writer read it.

## config/swarm.json

```json
{
  "name": "kund-amne",
  "kind": "findings",
  "variant": "lätt",
  "date": "2026-12-15",
  "question": "Beslutsfrågan i en mening.",
  "decision": "Vilket beslut underlaget ska bära, och vem som fattar det.",
  "recipient": "Beställaren och VD",
  "language": "sv",
  "deliverable": {"format": "docx", "max_words": 1500, "short_first": true},
  "models": {"research": "sonnet", "verify": "sonnet", "skeptic": "opus", "synth": "opus", "bulk": "haiku"},
  "budgets": {
    "searches_per_unit": 12, "fetches_per_unit": 10, "parallel": 8,
    "max_attempts": 2, "min_findings": 6, "min_verified": 3,
    "search_cap": 200, "quote_max_words": 15
  },
  "hypotheses": ["H1", "H2"],
  "fields": {"category": {"enum": ["a", "b", "c"]}, "brand": {"type": "string|null"}},
  "verdict_criteria": {
    "HÅLLER": "Läst primärkälla eller två oberoende; citatet bär påståendet med samma siffra, enhet, år och avgränsning.",
    "DELVIS": "Källan bär en del, eller en annan siffra, period eller avgränsning. Correction krävs.",
    "HÅLLER_INTE": "En läst källa säger emot. Correction krävs.",
    "OKÄNT": "Inget belägg hittat inom budget.",
    "EJ_LÄSBAR": "Källan finns men gick inte att läsa.",
    "KRÄVER_MÄNNISKA": "Bara en person kan avgöra."
  },
  "qa": {"sample_pct": 15, "chunk_size": 25, "max_items": 40, "pass_rate": null},
  "report": {"path": "out/rapport.md", "sections": ["Slutsats", "Det här talar emot", "Rekommendation", "Vad vi inte vet"],
             "max_words": 1500, "strict_numbers": false},
  "prices": {"sonnet": 1.2, "opus": 3.0, "haiku": 0.3},
  "api": {"effort_research": "high", "effort_verify": "medium", "max_tokens": 32000}
}
```

`fields` declares extra fields per finding (findings, corpus) or per entity (entities). A field spec is `{"enum": [...]}` or `{"type": "string" | "number" | "bool" | "list"}`, and any type may end in `|null`. Entity fields may use dot paths (`"api.booking_write"`). A declared field is always present in the output; unknown is `null`. `variant` is `lätt` (subagents) or `full` (`swarm_api.py`); the scripts do not read it, it tells the orchestrator. `prices` is optional, in USD per million tokens blended (mostly cache reads), for `estimate`. `api` is read only by `swarm_api.py` (orchestration.md, Variant Full). `pass_rate` is optional: with 25 items a rate measures noise, so acceptance is "no HÅLLER_INTE cited, every DELVIS corrected", not a percentage.

## config/units.json

```json
[{"id": "T1-01", "track": "T1", "title": "Kort titel",
  "mission": "Hela uppdraget, självbärande. Vad som ska fram, var det troligen finns, vilka vinklar och språk.",
  "hyp": ["H1"], "seeds": ["Namn att verifiera, inte fakta"]}]
```

Checked by `swarm.py units`: unique ids; non-empty mission; a mission never refers to another unit ("samma lins som T3-01" breaks, because the agent only sees its own unit); every `hyp` id exists in `swarm.json`. Write no expected answer into a mission ("håller troligen inte" primed one track). Units should be narrow and similar in size.

## Unit output, findings and corpus: out/raw/<unit>.json

```json
{
  "unit_id": "T1-01",
  "summary": "3-5 meningar, viktigast först.",
  "findings": [
    {
      "claim": "Ett påstående, en mening.",
      "detail": "2-4 meningar med siffra, enhet och år.",
      "status": "VERIFIERAT",
      "sources": [{"url": "https://...", "title": "...", "published": "2026-03-01", "read": true,
                   "quote": "ordagrant ur källan, originalspråk, högst 15 ord"}],
      "hypotheses": [{"id": "H1", "effect": "motsäger"}],
      "implication": "Vad det betyder för kunden, en mening."
    }
  ],
  "counter_evidence": [], "premise_breaks": [], "questions": [], "not_found": [],
  "searches": ["varje sökfråga"], "fetched": ["varje URL som faktiskt hämtades och lästes"]
}
```

All six finding keys and every declared field are required. Dashes and emoji fail in every string except `quote` and `title`, which are copied from sources.

## Statuses for findings

| Status | Criterion (checked by `swarm.py check` where marked) |
| --- | --- |
| VERIFIERAT | A source with `read: true` and a verbatim `quote` that carries the claim (checked), and that source is primary or a second independent source agrees (judgement) |
| INDIKATION | At least one source with a URL (checked), read or not |
| HYPOTES | Own inference. No source needed. Never support for a hypothesis |

`read: true` means the agent fetched and read the page; a search snippet is `read: false`. A read source must be in `fetched` (checked). `fetched` is self-reported, so this catches sources never opened by an honest agent, not a dishonest one: verification still matters. The researcher's status is a claim; the verifier's verdict counts.

## Unit output, entities

```json
{
  "unit_id": "nordic",
  "entities": [
    {
      "name": "Bolag AB", "url": "https://bolag.se", "aliases": ["Bolag", "namnet exakt som i indatan"],
      "category": "pms",
      "api": {"public_docs": true, "booking_write": null},
      "evidence": [{"field": "api.public_docs", "claim": "Öppen API-dokumentation finns.", "url": "https://bolag.se/api",
                    "read": true, "quote": "Our REST API lets partners create bookings"}],
      "unknowns": ["api.booking_write"]
    }
  ],
  "not_found": [], "searches": [], "fetched": []
}
```

Null means unknown, never false and never 0. A null field listed in `unknowns` was searched and not found; a null field not listed was not searched. Every non-null declared field needs an evidence row for that field with a URL (checked). Identity fields (`name`, `url`, `aliases`) need none, are never sampled and are never cleared.

**Dedupe in merge:** host first (without `www`; generic hosts such as LinkedIn, Facebook, app stores never join), then the name without legal suffix and diacritics, then aliases, and a name only joins when the hosts do not clash. The first non-null value wins; every other non-null value becomes a row in `out/conflicts.json`.

## Entities: config/weights.json and config/corrections.json

```json
{"rules": [{"name": "oppet_api", "field": "api.public_docs", "op": "true", "points": 3},
           {"name": "storlek", "field": "employees", "op": "gte", "value": 50, "points": 2}],
 "shortlist": {"size": 12, "min_points": 0, "always_include": ["Bolag AB"]}}
```

`op`: `true`, `false`, `eq`, `in`, `gte`, `lte`, `notnull`. Rule names are unique and fields must be declared. Score is points hit over the sum of positive points, times 100. Null scores 0 and counts in `unknown_share`, which is shown beside every score. `score --final` treats a field whose latest verdict is HÅLLER_INTE as null, and only reorders the preliminary shortlist plus `always_include`; nothing unverified slides in.

```json
[{"match": "Bolag AB", "field": "employees", "value": 120, "reason": "...", "source": "intern uppgift, beställaren, 2026-12-15"},
 {"match": "bolag.se", "exclude": true, "reason": "bygger inte bostäder"}]
```

Corrections are applied last in merge and always win. A correction becomes an evidence row with `url` "intern:" plus its source, so internal facts stay traceable. `exclude` moves the entity to `out/excluded.jsonl`; E-ids stay stable. A match that hits nothing is a warning.

## Kind claims: config/claims.json and verifier output

```json
[{"id": "C01", "claim": "Påståendet som det står.", "type": "siffra", "track": "T1",
  "origin": "input/analys.md, avsnitt 2", "quote": "ordagrant ur materialet"}]
```

`swarm.py claims --source <file>` (repeatable) checks every `quote` verbatim against the material. Verifier units write `out/raw/<track>.json`, and QA rounds write `out/qa/round<N>/verdicts_<k>.json`, in one shape:

```json
{
  "unit_id": "T1",
  "verdicts": [
    {"id": "C01", "verdict": "DELVIS", "criterion": "DELVIS", "confidence": "medel",
     "sources": [{"url": "https://...", "title": "...", "published": "2026-05-01", "read": true, "quote": "..."}],
     "finding": "Vad källan faktiskt säger.", "correction": "Formulering som håller.",
     "risk": "Vad som händer om vi säger det i rummet.", "question": "Fråga till kunden, eller null."}
  ],
  "not_found": [], "searches": [], "fetched": []
}
```

Verdict ids are `F012` for findings, `E003:api.public_docs` for an entity field, `C01` for claims.

## Verdicts

| Verdict | Use |
| --- | --- |
| HÅLLER | Criterion met. Needs a read source with quote (checked) |
| DELVIS | Needs a read source with quote and a `correction` (checked) |
| HÅLLER_INTE | Needs a read source with quote and a `correction` (checked) |
| OKÄNT | Searched within budget, nothing found |
| EJ_LÄSBAR | The source exists but could not be read (403, 429, login, paywall). Not a failure of the claim |
| KRÄVER_MÄNNISKA | Only a person can settle it: a call, a test with users, an app behind login |

Pass rate is HÅLLER over all verdicts except EJ_LÄSBAR and KRÄVER_MÄNNISKA. Verdict and confidence are separate. Every verdict needs a testable criterion in `verdict_criteria`: a scale without criteria collapses into DELVIS.

## IDs and rounds

F### findings, E### entities, S### sources, assigned by `merge`; C## claims, assigned in the register; K# new sources, assigned by the skeptic. Agents never number F, E or S. Ordinary unit files are numbered first and r2 files after, so a rerun never moves an existing ID. An r2 file adds to its unit's findings or entities; for claims, an r2 verdict replaces the earlier one per ID. Everything downstream cites IDs as `[F012]` or `[F012, S044]`.

## Other files

- `out/pilot.json`: `[{"unit": "T1-01", "tokens": 152000, "minutes": 14, "searches": 11}]`, from the task notifications of the pilot agents.
- `out/synth/utkast.md`: five lines of draft conclusion and the IDs it rests on, written by the orchestrator; `sample` reads it with `--report`.
- `out/qa/citecheck.md`: one row per cited sentence that does not hold (sentence, IDs, what the finding says, fix), and a count line.

## swarm.py

Standard library only, `python3` 3.9 or later. Run from the project root or pass `--root`. Every command prints a short summary; agents run `check` on their own file until it passes. Errors exit 1, warnings do not.

| Command | What it does |
| --- | --- |
| `init <dir> --kind <kind> --name <name>` | Copies the templates (with `units.<kind>.json` and, for entities, `weights.json`) and this script into a new project. Never overwrites |
| `units` | Checks `units.json`, and `claims.json` for kind claims |
| `check <file>` | Validates one unit or verdict file against this contract |
| `status` | One line per unit: ok, ogiltig, saknas, GIVEN_UP; totals |
| `mark <id,id>` | One attempt per unit in `out/attempts.json`, before a wave |
| `pending` | Units without a valid file, the next wave, GIVEN_UP units |
| `merge` | Builds the merged files. Prints totals, OMKÖR units (under `min_verified`), premise breaks, flagged hypotheses |
| `score [--final]` | Entities: scores, `unknown_share`, the shortlist |
| `sample --round N [--report <file>]` | Verification targets, in order: IDs cited in the report or draft, then VERIFIERAT and INDIKATION findings with a number, then `sample_pct` at random with seed N; capped at `qa.max_items`; grouped by source URL into chunks |
| `verdicts` | Merges verdict files, latest round wins per ID; pass rate, per track and unit, HÅLLER_INTE and DELVIS with corrections, missing verdicts, contradicted IDs cited in the report |
| `claims --source <file>` | Claim quotes verbatim against the material |
| `quotes --corpus <dir>` | Every quote verbatim against the corpus text for its URL |
| `report <file> [--client]` | Cited IDs exist, none is HÅLLER_INTE, HYPOTES not stated as fact, numbers cited (`strict_numbers`), sections in order, word limit, dashes and emoji. `--client` fails on any internal ID |
| `estimate --units N [--pilot out/pilot.json]` | Tokens, searches against the cap with a per-unit cap if over, waves, wall time, and USD if `prices` is set |

Quote matching normalizes Unicode (NFKC), quote marks, apostrophes, non-breaking and zero-width spaces, soft hyphens and runs of whitespace. It never removes or changes words. Case matters unless `--ci` is given. URLs are normalized without scheme, `www`, trailing slash and tracking parameters.

The hypothesis matrix weighs VERIFIERAT 3, INDIKATION 2 and HYPOTES 0, for and against. Flags: KONFIRMATIONSRISK (support but nothing against), EN KÄLLA (all support from one domain), SVAG (no VERIFIERAT support). A hypothesis with KONFIRMATIONSRISK gets a counter-evidence round before synthesis.

## swarm_api.py (variant Full)

Needs `anthropic` in a `.venv` and a login. Writes exactly the files above, so `swarm.py` does the rest.

| Command | What it does |
| --- | --- |
| `probe` | Login, model and accepted web tool versions (free) |
| `run [--only a,b] [--force] [--round 2 --extra "..."] [--dry]` | Research units without a valid file into `out/raw/` (kinds findings, entities, claims) |
| `verify --round N [--force] [--dry]` | QA chunks into `verdicts_<k>.json` |
| `cost` | Tokens, searches and USD per stage from `out/run_log.jsonl` |

Before a unit file is written, every source is checked against the call's own tool results: `read` is true only when the quote appears in a fetched page or code output (or the page was a fetched PDF), sources the call never saw are dropped, and statuses, entity fields and verdicts that lose their proof are downgraded (VERIFIERAT to INDIKATION or HYPOTES, field to null and `unknowns`, verdict to OKÄNT). `fetched` and `searches` are replaced with what the API did.

