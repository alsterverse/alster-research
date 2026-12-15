# Working in this repository

This repository is the alster-research skill and its plugin marketplace (`alster-research`, one plugin, `alster-research`). It is Tom Murray's method for research swarms, built at Alster. See README.md for the layout.

If you were asked to run or design a swarm, follow `skills/alster-research/SKILL.md` instead. These notes are for changing the skill itself.

## Where things live

- `skills/alster-research/SKILL.md` is the entry point: principles, modes, kinds, engines, flow, the floor, the Ramar block, the plan card and the final message. Keep it to what changes Claude's output; maintainer notes go here or in README.md.
- `skills/alster-research/references/` holds one file per concern. `contracts.md` is the single definition of file shapes, statuses, verdicts and `swarm.py` commands.
- `skills/alster-research/scripts/swarm.py` is the deterministic shell, standard library only, run with `python3`.
- `skills/alster-research/scripts/swarm_api.py` is variant Full: it runs research units and QA chunks through the Claude API and imports `swarm.py` for paths, validation and normalisation. It needs the `anthropic` SDK; `swarm.py` must never import it.
- `skills/alster-research/templates/` is copied into new projects by `swarm.py init`. Placeholders: `{{NAME}}`, `{{DATE}}`, `{{KIND}}`.
- `tests/` holds the tests. `research/` holds the session analyses the skill was built from; it is not committed because it names clients.

## Rules

- **Contract, script and templates move together.** A field, status or verdict added in `contracts.md` is checked in `swarm.py`, used in the role files in `templates/agents/`, and covered by a test. A role file never shows a schema that `swarm.py check` would reject.
- **Every rule cites a real run.** New floor items and pitfalls come from something that happened in a swarm, written without client names. Theory without a run behind it stays out.
- **Every new check gets a test,** including a case real output must not trip. A check that fires on good work teaches the model to ignore findings.
- **No client names, people or client data in shipped files.** Describe runs by kind and size ("a förstudie with 52 cells"). Details stay in `research/`.
- **No em dashes, en dashes or emoji in any file.** In code, write them as `\u` escapes.
- **Swedish and English.** SKILL.md and references are in English. Templates are in Swedish, because they are copied into projects and steer the language of the deliverable. README.md is in Swedish.
- **Platform limits change.** The search cap and concurrency defaults were read from the Claude Code binary in December 2026 (`CLAUDE_CODE_MAX_WEB_SEARCHES_PER_SESSION` 200, `CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS` 20). Recheck them when a run behaves differently.
- **Two variants, one contract.** Lätt (subagents, no key) and Full (`swarm_api.py`, API key) write the same files. A change to the contract is made in `swarm.py` and checked in both; `swarm_api.py` never writes a shape `swarm.py check` would reject.
- **Lätt is the default.** Most colleagues have no API key. Nothing in SKILL.md may require Full, and Full is chosen only when the requester asks for it.
- **No live API calls in tests.** `tests/test_swarm_api.py` uses a fake client and stubs the SDK when it is missing. Model IDs, tool versions and prices come from the claude-api skill; recheck them there when they change.
- **Version.** Bump `version` in `.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json` when the skill's behavior changes.

## Checks before committing

```bash
python3 -m unittest discover tests
```

```bash
claude plugin validate .
```

Both must pass. After a change to `swarm.py`, also run `init` into a temporary folder for each kind and run `units`, `status` and `pending` there.

## Learning from new runs

After a swarm, read its `LOGG.md`. A failure that is not specific to the client becomes a row in `references/pitfalls.md`, and a rule in SKILL.md or a check in `swarm.py` if it would have prevented it.
