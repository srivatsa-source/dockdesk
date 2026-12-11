# AGENTS.md

Instructions for coding agents working on DockDesk itself.

## What this repository is

DockDesk is a deterministic "type checker for docs and AI agent instruction files".
It extracts claims (commands, CLI flags, env vars, file paths, links, versions,
config keys) from Markdown/RST/MDX docs and agent files, builds a fact index from
code and manifests with tree-sitter, and verifies each claim with exact `file:line`
evidence. No LLM, no network, no Ollama by default.

## Principles (do not violate)

1. Deterministic first.
2. Precision over recall. A false positive costs trust. Only `error` when there is
   concrete evidence the claim is false.
3. Zero config.
4. Fast: cold run under 5 s and warm under 1 s on repos under 100k LOC.
5. Lives in the terminal, pre-commit, GitHub PRs, and coding agents via MCP.
   No dashboard.

Non-goals: dashboard, Discord, TUI, chat interface, vector DB, LangChain/LangGraph,
telemetry, accounts, cloud service.

## Layout

```
src/dockdesk/
  cli.py            Click entry point (`check`, `impact`, `baseline`, `mcp`)
  discovery.py      Doc/code discovery + gitignore handling
  extract/          Claim extraction from Markdown/RST/MDX
  facts/            tree-sitter Python/JS facts + manifest parsers
  verify/           Verification engine and rules
  report/           terminal, JSON, SARIF, GitHub output
  store.py          SQLite link/cache store (`.dockdesk/index.sqlite`)
  impact.py         `--since` / `--staged` impact mapping
  mcp_server.py     stdio MCP server
tests/              pytest suite (fixtures + near-miss regressions)
eval/               real-repo evaluation harness and reports
```

## Setup (Windows PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

POSIX:

```sh
python -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
```

## Build, test, lint, type check

Windows PowerShell:

```powershell
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m mypy src
.venv\Scripts\dockdesk.exe check . --fail-on never
```

POSIX:

```sh
.venv/bin/python -m pytest -q
.venv/bin/python -m ruff check .
.venv/bin/python -m mypy src
.venv/bin/dockdesk check . --fail-on never
```

All four commands are expected to succeed (the self-check is advisory and may still
report stale legacy README claims until the v4 README rewrite lands).

## Evaluation harness

```powershell
.venv\Scripts\python.exe eval\run.py --lock eval\heldout2.lock.toml `
  --results-dir eval\heldout2_results --out-csv eval\heldout2_findings.csv
```

Clones are read-only into `.eval-cache/` (gitignored). Never install, build, import,
or run anything from an evaluation target repository.

## Working rules

- Commit after each logical step with conventional commit messages.
- Keep `HANDOFF.md` current at the end of every session.
- Do not hardcode repo-specific behavior into rules. Every FP fix needs a
  real-FP-derived near-miss test and a true-positive test.
- Never tune on a set you report as held-out. Label tuned sets as "tuned".
- Run the command that proves a claim before marking it done.
