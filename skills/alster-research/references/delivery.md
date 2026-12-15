# Delivery

The swarm's output is evidence and a recommendation in the recipient's format. The requester reads the first screen and decides; everything else is an appendix.

## What requesters have asked for, in their words

- "ge mig bara top level punkter och en kort tldr" after a 9 300-word report, and the next day: "för långt och boring".
- "inte mängden frågor men varje fråga är för lång": 306 open questions boiled down to 14 short ones was what got used.
- "ett vanligt word dokument", "nej i en pdf tack", "ge mig det som en html fil inte en artifact": the format is the requester's call; ask once if it is not in the order.
- "varför har vi bytt till engelska?": the deliverable language comes from `config/swarm.json`; agents drifting to English is a defect.
- "ta bort nästa steg ur pdf for now": the requester's conclusion can differ from the synthesis. Write to their decision and keep every sentence true ("say it is not proven, not that it is dead").

## Order of the deliverable

1. The conclusion in one or two sentences, with the recommendation.
2. Three to five points that change something, each with its strongest source.
3. What speaks against, said plainly.
4. Decisions for the requester (or the client), each with a recommendation.
5. Questions only the client can answer, one line each.
6. What we do not know, and what would settle it (a test plan when people are needed).
7. Appendix: the full synthesis, the hypothesis register, the source list.

Default lengths: a memo for management or a stakeholder one page; a meeting brief one page; a förstudie main text under 2 000 words with the rest in appendices. `report.max_words` enforces it.

## Internal and client versions

- The internal version cites IDs (`[F012]`) and keeps statuses, so every sentence can be traced and checked.
- The client version has no internal IDs (`swarm.py report --client` fails on any), states only verified facts as facts, turns assumptions into questions, and lists sources at the end.
- Do not expose the method in a client deck when it is the product: panels, prompts and scoring rules let a client rebuild the work without you.

## Formats

| Format | Mechanics | Look |
| --- | --- | --- |
| Excel | The xlsx skill; build it from merged data with a script in the project | anti-slop (spreadsheets) |
| Word or PDF memo | The docx or pdf skill; the generator script lives in the project, never the scratchpad | anti-slop (documents) |
| Deck | The pptx skill or HTML | anti-slop, plus alster-look and alster-deck when Alster sends it as Alster |
| HTML file | A standalone file; render to PDF with headless Chrome when needed, with a check that stops on overflow | anti-slop |
| Claude artifact | Only when the requester asks for one | anti-slop |

Load anti-slop before the first visual file, every time. Client-branded and prototype work never gets Alster's look.

One source of text: the deliverable is generated from the report and the merged data, not retyped into a render script. Word-level corrections from the requester and colleagues ("mål", not "mått") must re-render in seconds.

**Excel specifics:** sheets Sammanfattning, the ranked list, Alla, Källor (evidence and QA status per row), Okänt (unknowns and conflicts), Metod (rules verbatim and dated); formulas, not typed totals; an editable cell for any assumption such as a price; text starting with `=` escaped; booleans as Ja, Nej, Okänt; long text handled, never silently cut.

## The evidence bank

`out/findings.jsonl` or `out/entities.jsonl` plus `out/sources.csv` is the asset. In one case it was reused five days later as the source bank for a follow-up deck, 26 F-ids rechecked live. Keep IDs stable and the files in the project.

When internal information arrives after the run (a client's own data, an interview, an answer from the client), add it as evidence with its origin ("intern uppgift, vem, datum"; for entity lists through `config/corrections.json`), not only into the deck. In two runs the most valuable facts of the final deliverable had no source in the data.

## After delivery

- Write what broke and how it was fixed to `LOGG.md`. If it is not specific to this client, tell the requester it belongs in the skill: one run repeated three bugs another had fixed the day before, because only the order was reused.
- Do not offer to send, publish or share the result to anyone. The requester decides who sees it.
