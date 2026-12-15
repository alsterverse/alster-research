# Kinds

Pick one kind per swarm. A run can chain two (a claims register extracted from a corpus, entities that feed a findings round), but each stage has one kind, one unit and one output shape.

## findings: an open question with hypotheses

**Use for** a förstudie, a market or strategy question, "does this concept hold", "how do brands like X do Y".

**Units.** A narrow topic or lens with one to three hypotheses to test. Similar size: one unit that holds fifteen markets or nine companies takes three times as long as the rest and sets the wall time. Typical sizes: 6 to 12 units for a validation in under half an hour, 30 to 50 units in 6 to 10 tracks for a full förstudie. A track is 3 to 8 units that one track synthesis reads.

**Hypotheses** live in `config/context.md` as H1..Hn, each written so it can be false, each with what would decide it ("avgörs av"). Agents may not invent new H-ids; a new idea goes in `counter_evidence` or `questions`. The client's and the team's own numbers and beliefs are hypotheses, never sources.

**Skeptic units.** Two or three units whose mission is to argue against the main thesis, with a duty to report the counter-evidence they could not kill. In one validation the skeptics were the most productive agents: one skeptic's own counter-evidence overturned its own verdict, and the synthesis said so.

**Measured hypotheses.** When a hypothesis can be measured (latency, accuracy, conversion in a test), set the threshold and the decision rule before any code, measure with a harness that writes rows to a results file, and let the report cite result files only. Steps that need a person (a listening test, calibrating a judge against a human) get an owner and a date in the plan, or move to the test plan; left unplanned they never happen.

**Output.** Unit files with findings (contracts.md). Merge gives `findings.jsonl`, digests per track, the hypothesis matrix and `gaps.md`.

**Delivery.** A decision memo with the conclusion first; a hypothesis register (supported, contradicted, open, with what decides the open ones); questions only the client can answer; what data a next swarm needs.

## entities: every X of a type

**Use for** vendors, competitors, prospects, partners, sites, products.

**Two layers when a register exists.** A cheap deterministic universe (company register bulk files, a sitemap, a public list) gives the total and the market size. A curated, verified layer gives the ranking. Rows that only come from the register never score above the floor, because registers classify on boilerplate (a company's articles of association can read like a builder's and belong to a bathroom firm).

**Units.** A segment (geography, category, role) with seed names and a max count, or a batch of names to enrich. For enrichment the pattern that worked is a queue: a script writes the names that lack facts to `out/queue_<n>.json`, every agent gets the same instruction file plus its own batch file and output path, and the prompt is three lines. The output must repeat each input name exactly in `aliases`, so the merge can join on it.

**Lists and comparison sites** are used to find names, never as evidence for a field.

**Fields** are declared with types in `config/swarm.json`. Null is unknown. Every non-null field has an evidence row. Two fields usually decide a build-or-buy or a prioritization; name them in the order so agents spend their budget there (for systems: `booking_write`, `webhooks`; for prospects: recent activity).

**Dedupe** on the website host, then on the name without legal suffix, then on aliases. Generic hosts (LinkedIn, Facebook, app stores) never join two entities. Product lines that share a domain with their parent need an explicit rule.

**Scoring** is deterministic, from weights in config. Show `unknown_share` next to every score so a low score from unknowns is not read as a no. The final ranking only counts verified fields; an important entity with mostly unknown fields is verified on purpose, not left to drop out.

**The gate that pays most:** before the expensive verification, simulate two or three weight variants and show the top ten of each. In one run every local agency scored on geography alone and filled the top ten; the requester picked a variant in three words and the shortlist changed.

**Known to us.** If a CRM connector is available, match entities on domain against it (read only) and fill "känd" and "ägare" instead of leaving empty columns. Never write to the CRM without asking.

**Delivery.** Excel: Sammanfattning (with the market as an interval and the price assumption in an editable cell, formulas not typed numbers), Prio or Shortlist, Alla, Källor (evidence and QA status), Okänt (unknowns and conflicts), Metod (the rules verbatim with date). A one-page summary on top.

## claims: verify what given material says

**Use for** a pitch before a meeting, a prototype's promises, a website's claims, a colleague's analysis before it goes to a client.

**Extract first.** Write `config/claims.json` from the material: each claim with its type (number, rule, promise, UX choice, assumption), where it was made and a verbatim quote. Run `swarm.py claims --source <file>` so the register says what the material says. 20 to 80 claims is the useful range. Show the register to the requester before verifying, unless in Fast mode. The units are then the verification: a claims swarm needs no separate sample round, only your own check of the claims the brief rests on.

**Units** are tracks of claims that share sources (market numbers, regulation, competitors, reviews, product). Agents work as lenses over the register; anything they find outside it is a gap with `claim_id` null.

**Verdict criteria** go in `config/swarm.json` and must be testable. Four statuses without criteria put 18 of 23 claims in "partly"; six statuses with machine definitions were reproducible across six runs.

**Code first where the claim is typed.** A quote on a page, a count, a form field, a price on a date: a script with snapshots decides these (rendered and raw HTML, fetch time, sha256, screenshot), and the LLM only writes the code, finds the sources and judges the unclear ones. Rendering matters: a fetch without JavaScript read an old price from the server HTML that the visible page had already changed. Add a control claim that must pass and one fake that must fail; if a control misbehaves the whole report is stamped EJ TILLFÖRLITLIG.

**Our own data** is the best source for numbers: a script that pulls the raw series and computes the figure, with the method and caveats written into the data file.

**Persona panels** produce hypotheses for a test plan, never evidence.

**Delivery.** For a meeting: say this, drop this, three numbers with formula and source, questions for the gatekeeper, the strongest objections and the ask. For a concept: verdict per claim, the gaps ranked, the changes to make, and a test plan with five to eight real users. Never "validerat": what only people can settle is marked KRÄVER_MÄNNISKA and goes in the test plan.

## corpus: lenses over a fixed body of text

**Use for** how a client communicates on its site, a content inventory, a codebase audit, a document archive.

**Collect first, deterministically.** Crawl politely (robots.txt, one request per second per host, retries, render JavaScript only when it at least doubles the text so a cookie banner is not content), keep raw and rendered text, write `corpus/index.json` mapping URL to text file. Counts and frequencies come from a script, never from a model: lenses that counted on their own gave 11, 14 and 16 for the same word.

**Recon before the plan.** Check that the unit exists in the corpus. A plan for one agent per case page met a site with no case pages.

**Lenses** read the whole corpus with one question each (positioning, offer, proof, audience, tone, conversion, competitors). Give every lens a "Fastställt" block with facts you have already checked, and a word limit per field. An upstream error (a generic page title taken as the page name) hits every lens at once, so spot-check the reasoning against the source even when every quote passes `swarm.py quotes`.

**Code as corpus.** General-purpose agents told to read only and write only their own file under `out/`, in a worktree locked to one commit (Explore agents cannot write files, so they break floor 1); the commit is named in the report. Evidence is file:line, verified with `grep -n`. Mark every statement [V] verified in code or [B] bedömning. Quantify deterministically over per-file judgements. Facts about the world go in a list to verify later. No code changes.

**Versions.** A new premise is a new project with the old report in `input/prior/` for the synthesis only; the v2 lenses do not read v1. Check that every lens has at least one finding with new evidence: a v2 that only reread v1's labels added nothing.

## bulk: hundreds of uniform items

**Use for** building or translating many pages, extracting fields from many files, classifying tickets.

- The Workflow tool, Haiku by default. Sonnet for 300 translations was stopped mid-run as too expensive; Haiku did them with zero failures at a fraction of the cost.
- Every item is validated by a script the agent runs until it passes.
- Pilot two to five items, check plan usage, then run. If usage runs out, stop and wait for the requester; never continue on extra spend.
- Resume from disk: a status script lists done, invalid and missing items from the files, so a killed run restarts where it stopped.
- Parallel writers never share a file or a database.
- Results over about 100 000 characters are read from files, not from the notification.
- The model perceives, the code counts. A judge asked "is it exactly seven buttons?" said yes to six; asked to list the buttons, with the code counting the list, it got seven of seven. Never ask a question that contains its own answer.
