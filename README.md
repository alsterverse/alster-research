# alster-research

Tom Murrays metod för research-swarms i Claude Code, framtagen på Alster. Skillen får Claude att designa, bygga, köra och leverera en swarm: många smala agenter parallellt, ett deterministiskt skal av skript runt dem (schema, id, merge, poäng, citatkontroll, rapportkontroll), verifiering och en skeptiker, och till sist en kort leverans i mottagarens format.

Metoden och skillen är framtagna och förvaltas av Tom Murray ([@Tommurray44](https://github.com/Tommurray44)). Skriv till Tom eller öppna en issue i repot med frågor, fel och förslag.

Skillen bygger på en genomgång av alla swarms Tom körde på Alster mellan september och december 2026: förstudier, kartläggningar av leverantörer och konkurrenter, verifiering av pitchar och prototyper, kodgranskningar och massproduktion med hundratals agenter. Det som fungerade blev regler och skript, det som gick sönder blev golvet.

## Vad den gör

| Läge | När |
| --- | --- |
| Order | Skriv en build order att klistra in i Claude Code (i claude.ai eller i Claude Code) |
| Run | Bygg och kör, från en inklistrad build order eller från en fråga |
| Delta | Kör om delar av en befintlig swarm mot en ny premiss eller för att fylla luckor |
| Fast | "kör bara": inga frågor, bara de hårda grindarna |

Fem typer av swarm, var och en med sin arbetsenhet, sitt kontrakt och sin QA:

| Typ | Till exempel |
| --- | --- |
| findings | Förstudie, marknadsfråga, "håller konceptet" |
| entities | Alla leverantörer, konkurrenter eller prospekt av en typ, med Excel |
| claims | Håller påståendena i en pitch, en prototyp, en sajt eller en kollegas analys |
| corpus | Linser över en crawlad sajt, en kodbas eller ett dokumentarkiv |
| bulk | Hundratals likadana uppgifter: extrahera, klassa, översätta |

Två varianter, med samma build order, kontrakt, QA och leverans:

| Variant | Kräver | När |
| --- | --- | --- |
| Lätt | Bara Claude Code. Ingen API-nyckel | Standard. Upp till cirka 40 agenter, allt på prenumerationen. Den som de flesta kollegor kör |
| Full | API-nyckel eller `ant auth login`, och paketet `anthropic` | Fler enheter eller fler sökningar än sessionens tak, obevakade eller upprepade körningar, och när varje källa ska kontrolleras mot det API:t faktiskt hämtade. Kostar API-pengar |

I Full körs research och verifiering av `scripts/swarm_api.py` i stället för subagenter. Ett citat räknas som läst bara om det står i en sida API:t hämtade, URL:er som aldrig dök upp stryks, och allt loggas för kostnadsuppföljning. Syntes, skeptiker och rapport körs som subagenter i båda.

## Innehåll

```
skills/alster-research/
  SKILL.md               ingången: principer, lägen, typer, motor, flöde, golvet, Ramar-blocket
  references/            en fil per fråga: kinds, orchestration, contracts, qa, delivery, order, pitfalls
  scripts/swarm.py       deterministiskt skal, bara standardbiblioteket
  scripts/swarm_api.py   variant Full: research och verifiering mot Claude API
  templates/             CLAUDE.md, config och rollfiler som swarm.py init kopierar in i ett nytt projekt
tests/                   tester för swarm.py
research/                genomgången av sessionerna (committas inte)
```

## Installera

Lokalt, som de andra Alster-skillsen:

```bash
ln -s "$HOME/Desktop/swarm-skill/skills/alster-research" "$HOME/.claude/skills/alster-research"
```

Som plugin, när repot ligger på GitHub:

```bash
claude plugin marketplace add alsterverse/alster-research
```

```bash
claude plugin install alster-research@alster-research
```

## Använda

Säg vad du vill swarma, eller klistra in en build order:

- "swarma fram alla PMS-leverantörer för camping i Norden, Excel"
- "verifiera påståendena i pitchen inför kundmötet i morgon"
- "order: förstudie inför anbudet till X, beslut: vad vi rekommenderar"

Claude svarar med ett planeringskort (enheter, modeller, budget, prognos) och kör sedan. En liten swarm (upp till cirka 12 enheter eller ett mötesunderlag) körs rakt igenom utan pilot och stickprovsrunda. En stor swarm börjar med två till tre enheter och tar resten i vågor.

En sak att veta: alla agenter i en session delar på 200 webbsökningar. Ska en swarm göra fler höjer du taket innan körningen med `CLAUDE_CODE_MAX_WEB_SEARCHES_PER_SESSION` under `env` i `~/.claude/settings.json`, och startar en ny session.

## Variant Full, en gång per projekt

```bash
python3 -m venv .venv && .venv/bin/pip install -U anthropic
```

```bash
ant auth login
```

Eller `ANTHROPIC_API_KEY` i miljön eller i projektets `.env`. Kör sedan `.venv/bin/python3 scripts/swarm_api.py probe` för att kontrollera inloggning, modell och verktyg utan kostnad.

## Underhåll

Se CLAUDE.md. Tester:

```bash
python3 -m unittest discover tests
```

## Licens

MIT-licensierad, upphovsrätt Alster: se [LICENSE](LICENSE). Metoden och skillen är framtagna av Tom Murray.
