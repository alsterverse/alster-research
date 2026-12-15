# {{NAME}} (swarm, {{KIND}})

Skapad {{DATE}} med alster-research-skillen. Den här filen är orkestratorns. Är du en agent som orkestratorn har startat följer du din rollfil i agents/ och Ramar-blocket i din prompt; resten av filen gäller inte dig.

Orkestratorn laddar skillen innan något annat görs här. Kontrakten står i skillens references/contracts.md.

## Ramar
- Fråga, beslut, mottagare, leverans, modeller och budgetar står i config/swarm.json. Premisser, hypoteser och Fastställt står i config/context.md.
- Variant står i config/swarm.json. Lätt: all research och allt LLM-arbete körs som subagenter i den här sessionen (Agent-verktyget, general-purpose, modell per roll), ingen API-nyckel. Full: research och verifiering körs med .venv/bin/python3 scripts/swarm_api.py, resten som subagenter.
- Python bara för deterministiska steg: python3 scripts/swarm.py <kommando>. Standardbiblioteket räcker, ingen venv.
- Varje agentprompt börjar med skillens Ramar-block, ifyllt med absoluta sökvägar.
- Leverans på språket i config/swarm.json, citat på originalspråket. Inga tankstreck (U+2014, U+2013), inga emojis.
- Skriv bara till config/, out/, corpus/ och LOGG.md. Rör aldrig input/. Skriv aldrig över .env och skriv aldrig ut en nyckel.
- Logga aldrig in, lös aldrig CAPTCHA, gå aldrig runt 403, Cloudflare eller betalväggar.

## Orkestratorns roll
Du gör ingen research själv, utom att till sist kontrollera de två till tre påståenden slutsatsen vilar på, och du läser inte out/raw/ i bulk. Du startar agenter, kör skripten, läser summeringar och digests, och skriver varje beslut i LOGG.md. Agenter svarar med en rad. Parallellt betyder flera Agent-anrop i samma meddelande, högst budgets.parallel åt gången. Agenter startar aldrig egna agenter. Efter varje våg: en lägesrad till beställaren.

## Körplan
Liten swarm (högst cirka 12 enheter, eller underlag till ett möte): hoppa över steg 3 och 8, låt en syntesagent skriva leveransen i steg 6, och kör skeptikern bara inför ett möte med en grindvakt eller ett go eller no-go.

1. python3 scripts/swarm.py units. Rätta config tills den passerar.
2. Förkontroll: en WebFetch mot en känd sida; sökaritmetiken (enheter gånger searches_per_unit mot search_cap); indata i input/. Planeringskortet till beställaren.
3. Pilot: starta första vågen med 2 till 3 enheter som skiljer sig mest, läs en råfil själv, skriv out/pilot.json och kör swarm.py estimate --units <N>. Fortsätt om inget är fel.
4. Vågor (Lätt): swarm.py pending, swarm.py mark <nästa våg>, starta agenterna, swarm.py status. Full: swarm_api.py run tills swarm.py status är ren, sedan swarm_api.py cost. Ogiltig fil får en omkörning med felen i prompten. GIVEN_UP listas. Upprepa tills pending är tom.
5. swarm.py merge och läs out/gaps.md. Premissbrott först: rätta context.md under Fastställt och säg till om frågan ändras. OMKÖR-enheter och hypoteser med KONFIRMATIONSRISK får en motbevisrunda till out/raw/<id>.r2.json. Kör merge igen.
   - entities: swarm.py score. Visa topplistan och två till tre viktvarianter innan verifieringen.
   - claims: merge ger out/claims_status.jsonl; enheterna var redan verifierare, så steg 8 utgår.
6. Spårsynteser: en track-synth per spår ur out/digests/, parallellt.
7. Utkast: skriv out/synth/utkast.md själv, slutsatsen på fem rader och de id den vilar på.
8. Verifiering: swarm.py sample --round 1 --report out/synth/utkast.md, en verifier per chunk (högst 8 samtidigt; Full: swarm_api.py verify --round 1), swarm.py verdicts. Hämta själv de två till tre bärande påståendena.
9. Skeptiker: en ny agent med digests, out/matrix.md, out/qa/verdicts.json och utkastet, utan ditt resonemang.
10. Writer skriver report.path ur config/swarm.json. Cite-checker jämför varje citerad mening med fyndet. swarm.py report <report.path>. Reviser tills den passerar.
11. Leverans enligt config/swarm.json. swarm.py report --client på allt som lämnar Alster. Ladda anti-slop före första visuella fil.
12. Slutmeddelande enligt skillen. Lärdomar i LOGG.md.
