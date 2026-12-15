# Build orders

Most swarms are designed in claude.ai and pasted into Claude Code as a build order. This file is for writing one (mode Order) and for reading one (mode Run).

## What the good orders had in common

- An assumptions block on top that can be changed before the run ("Antaganden (ändra i steg 1 om fel): svensk marknad primärt, tidsfönster 18 månader").
- The decision and the recipient, not only the topic. The one order with neither (100 cells on what people talk about) was never run.
- Hypotheses to falsify, each with what decides it, and the client's own numbers marked as claims.
- Self-contained units, seed names marked as names to verify, and the two fields or questions that decide the case named outright.
- Budgets: searches and fetches per unit, parallelism, a cost or usage ceiling. The order without one had the budget question reopened four times mid-run.
- Scripts specified as behavior in prose, with test cases and planted errors, not as code. Claude Code wrote them well and tested them offline before any agent ran.
- Verbatim marking only where wording matters: context, units, rules, report sections. Mechanics are left to the skill.
- A pilot gate with what to show ("antal rader per segment och tio exempelrader"), and measurable acceptance criteria that can actually be met (no contradicted claim cited, every partial one corrected; two runs never reached an 80 % pass rate, mostly because of unreadable pages).
- The inputs that must exist before the run, and a stop if they are missing.

## What went wrong in orders

- `.claude/agents/` files and per-agent `tools:` lists: they did not load or took away Bash. Put role changes in `agents/`.
- A browser server per agent: required in the slowest run, not needed for research.
- Full model IDs: outdated within weeks. Use aliases.
- `.env` content with an empty key: overwrote the key the requester had just added.
- A unit holding fifteen markets or nine companies: the long tail of the run.
- "Samma lins som T3-01": the agent never sees T3-01.
- No search arithmetic: the shared cap ran out in the first wave in five runs.
- Chat text pasted along with the order ("Klistra in i Claude Code i en tom mapp", "Skicka översikten hit när den är klar"): harmless, but write the order so it can be copied as one block.

## Template

```
# Build order: <namn>-swarm (<kind>)
Använd alster-research-skillen. Kör i en tom mapp: <sökväg>.

## 0. Ramar
Mål: <beslutsfrågan i en mening>.
Beslut den bär: <beslut och vem som fattar det>. Mottagare: <vem>. Leverans: <format, längd, språk>. Deadline: <datum>.
Antaganden (ändra före körning om fel): <marknad, tidsfönster, avgränsningar>.
Variant: Lätt (subagenter i Claude Code, ingen nyckel) | Full (swarm_api.py mot Claude API, nyckel finns, budget <USD>).
Modeller: research sonnet, verifiering sonnet, skeptiker opus, syntes opus.
Budget: <N> enheter, <S> sökningar och <F> hämtningar per enhet, högst <P> parallellt. Lätt: sökningar totalt <N x S>; är det över 180 höjer jag taket innan körning eller kör Full.
Indata i input/ innan körning: <mötesanteckningar, export, tidigare underlag>. Saknas något: stanna och fråga.

## 1. Init
python3 <skill>/scripts/swarm.py init <mapp> --kind <kind> --name <namn>

## 2. config/context.md (ordagrant)
Fastställt: <fakta vi redan vet, med källa>
Kundens egna ord: <citat ur anteckningar, med källa>
Hypoteser (försök fälla dem):
H1 <påstående som kan vara fel>. Avgörs av: <vad som skulle avgöra>
Regler utöver skillen: <källor som inte får användas, språk, avgränsningar>

## 3. config/units.json (ordagrant)
<en rad per enhet: id, track, title, mission (självbärande), hyp, seeds>

## 4. config/swarm.json: ändringar mot mallen
<fields, verdict_criteria, report.sections och max_words, qa.max_items>

## 5. Rollfiler: tillägg
<bara det som skiljer, t.ex. "Notera alltid om leverantören säljer egen hårdvara">

## 6. Egna skript (bara om det behövs)
<beteende i prosa: indata, utdata, regler, testfall med planterade fel>

## 7. Grindar
Pilot: <id, id, id>. Visa <siffror, exempelrader, var reglerna sorterar fel> innan full körning.
<övriga grindar: konkurrentlistan innan crawl, viktvarianter innan verifiering>

## 8. Acceptans
swarm.py status: <N> av <N> ok, högst <K> GIVEN_UP.
swarm.py merge: minst <X> VERIFIERAT per spår; varje hypotes med KONFIRMATIONSRISK har fått en motbevisrunda.
swarm.py verdicts: inget citerat id med HÅLLER_INTE, varje DELVIS rättad, de bärande påståendena kontrollerade av orkestratorn.
swarm.py report på rapporten och --client på leveransen: 0 fel.
Läs manuellt före leverans: <högst fem saker>.
```

## Delta orders

A change to a swarm that already ran: number the changes, say what to rerun (units, verification, synthesis) and where the new output goes (`<unit>.r2.json`, or a new project for a new premise), state that the prior result goes to synthesis only, and give the acceptance for the delta. A thirteen-minute delta order turned one meeting brief into the right one for another market.

## Reading an order in mode Run

- Follow it. Files marked "exakt" or "ordagrant" are copied verbatim.
- Where it conflicts with the floor (agent files in `.claude/agents/`, no budget, a browser server per agent), keep the order's intent, use the skill's mechanism, and log the change in `LOGG.md`.
- Where it is silent, the skill's defaults apply.
- Patch only what breaks in a real run, and name every patch in the final message.
