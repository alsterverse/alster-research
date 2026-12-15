# QA

QA is a ladder, cheapest rung first. Every rung caught something in a real run that the rung below missed.

A small swarm (SKILL.md, Size) uses rungs 1, 2, 7, 9 and 10: the script checks, your own check of the claims the brief rests on, and the requester. A claims swarm skips rung 4, because its units already are verifiers.

| Rung | Who | Catches |
| --- | --- | --- |
| 1. `swarm.py check` on every unit file | The agent itself, until it passes | Broken JSON, enums, sources marked read that were never fetched, quotes too long, dashes, unknown hypotheses, fields without evidence |
| 2. `swarm.py merge` | Script | Duplicates, conflicting values, units under `min_verified`, premise breaks, hypotheses with KONFIRMATIONSRISK |
| 3. `swarm.py claims` and `quotes` | Script | A claim register that misquotes the material; quotes not on the page |
| 4. Verification agents on a sample | Agents | Wrong number, year or scope; one source dressed as two; stale figures; misattribution |
| 5. Track synthesis | Agents | Arithmetic errors, contradictions between units, single-source numbers, a premise in `context.md` the findings contradict |
| 6. Skeptic | Agent in fresh context | The conclusion itself; circular support; the competitor nobody looked at |
| 7. The orchestrator | You | The two or three claims the conclusion rests on |
| 8. Cite checker | Agent, no web | Report sentences that say more than the finding they cite, sums and shares that do not add up, findings used without their correction |
| 9. `swarm.py report` and `report --client` | Script | Orphan citations, contradicted IDs still cited, hypotheses stated as fact, missing sections, length, internal IDs in a client text |
| 10. The requester | Person | "Läs manuellt före mötet": at most five items, each with the file and the line |

## Verification agents

- **Input** is one chunk from `swarm.py sample`. Items are grouped by source URL, so each page is fetched once and every claim on it is judged together.
- **Instruction:** fetch the source, compare number, unit, year and scope, quote the page, and give one verdict per item from `verdict_criteria`. At most three fetches per item; the job is to check, not to find new support.
- **Blocked is not false.** A 403, 429, login wall or paywall is EJ_LÄSBAR. An app, a phone call or a test with users is KRÄVER_MÄNNISKA. Neither counts in the pass rate. In one run most of the shortfall against an 80 % target was unreadable pages, not wrong claims.
- **The verifier does not know what its verdict triggers.** A checker that knew a flag would zero a whole field started choosing statuses tactically.
- **Select by budget, load-bearing first.** A selection rule that picked 91 % of all claims meant re-verifying everything. `sample` takes the IDs cited in `out/synth/utkast.md` first, then findings with a number, then a random share of the rest, and stops at `qa.max_items` (40 by default).
- **A new round, a new seed.** Round 2 checks the corrections and a fresh sample. Reusing the seed turned the next round into a retest of the fixes, not a new measurement.
- **The researcher's status is a claim.** In one run claims the researchers marked VERIFIERAT held 72 % of the time and those marked INDIKATION 84 %. The verifier's verdict is the one that counts.

What verification caught in practice, mostly overstatement in synthesis rather than research errors: a product counted twice, "14 countries" that were 15 with one duplicate, a cost range added up wrong, a price level taken from a mirror copy, a share that only applied to one market, a population figure ten years older than the census that replaced it, a customer count that differed from its source.

## Applying verdicts

- A HÅLLER_INTE or DELVIS item gets its `correction` in every text that uses it; `report` fails while a contradicted ID is still cited.
- When verdicts clear fields in an entity list, three protections hold from day one: identity fields (name, url, aliases) are never cleared; a field stays if any verdict on it is HÅLLER; "unknown" never overwrites a supported value. Two runs each learned one of these mid-run.

## Skeptic

- **Fresh context.** It reads the digests, the matrix and the draft conclusion. It does not get your reasoning or a list of "known weaknesses": a primed skeptic repeats them.
- **Duty:** the strongest case against the conclusion and each hypothesis. For each objection: what speaks for it, what speaks against, and the test that would settle it. At most ten searches; new sources get K-ids.
- **Output:** a list "Måste åtgärdas före <mottagare>" and the changes it forces. In one förstudie the skeptic changed eight conclusions, including one that was supported only by our own inferences: the matrix had passed because HYPOTES findings were counted as support. `swarm.py merge` no longer counts them, but the skeptic still reads the matrix.
- **Persona variant** for a meeting with a gatekeeper: "Du är <köparen>. Du riskerar ditt interna rykte om du för vidare en leverantör som visar sig naiv." Ask for the ten questions they will ask, three reasons to say no, the sentence that would make them say yes, one number and the ask. Its questions are the claims of the next version.

## Synthesis as review

Tell every track synthesis to check the arithmetic, contradictions between units, numbers that rest on one source, and facts in `config/context.md` that the findings contradict. In one run the track syntheses found a miscalculated hour estimate, a price that only came from a mirror copy, and that a headcount stated in the context was wrong.

## Your own check

Fetch the two or three claims the conclusion rests on yourself, after the verifiers. Twice this found something the agents had missed: a competitor that already did what the client thought was unique, and a fact that changed the recommendation.

## Planted answers and controls

- Put one known fact or one known inconsistency in the inputs (a made-up name in a spreadsheet, a known count) and check that the agents found it. If they did not, they did not read.
- Deterministic checks get a control that must pass and a fake that must fail. If a control misbehaves, the report is stamped EJ TILLFÖRLITLIG.

## All green is a signal

Every claim VERIFIED and every check passed means look again, claim by claim. In one run a clean 24 of 24 hid three false positives: footer contact details counted as a facility's, a newsletter form counted as a lead form, a site picker counted as a booking field. Checks without counter-examples pass false positives.

## Human steps

Everything marked KRÄVER_MÄNNISKA, every listening or user test and every calibration against a person goes in the test plan with an owner and a date, or it does not happen. A simulation cannot settle demand: in one run a single call with the buyer's HR lead overturned what nine agents and a persona panel had pointed to but could not decide.
