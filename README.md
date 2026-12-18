# DockDesk

> **Status: research prototype. Advisory only. Not recommended as a CI gate.**

DockDesk is a deterministic linter for claims in documentation and agent instruction files. It extracts commands, flags, environment variables, file paths, links, version constraints, and config keys, then checks them against code and manifests with exact `file:line` evidence. It does not use an LLM, a network service, or a vector database.

## Quick start

```sh
pip install -e .
dockdesk check . --fail-on never
dockdesk check . --since origin/main
```

## What it checks

- CLI commands and flags used in docs or agent files
- Environment variables read by code
- File paths and relative links
- Python and Node version constraints
- Config keys and manifest scripts

DockDesk works on Markdown, RST, and MDX, including `AGENTS.md`, `CLAUDE.md`, and similar instruction files. It also supports change-scoped runs with `--since` and `--staged`, JSON, SARIF, and GitHub output, and an MCP server.

## Evidence

The frozen v4 ruleset was measured on `176` commits across `22` repositories and on `51` in-scope recall cases. The results are not good enough for a blocking gate:

- Row-level precision: `8 / 1676 = 0.48%` (Wilson 95% `0.24%-0.94%`)
- Per-commit precision, the view a PR bot would experience: `3 / 15 = 20.00%` (Wilson 95% `7.05%-45.19%`)
- Combined in-scope recall: `30 / 51 = 58.82%` (Wilson 95% `45.17%-71.25%`)

Read [POSTMORTEM.md](POSTMORTEM.md) for what failed and why, and [BENCHMARK.md](BENCHMARK.md) for the full precision and recall tables, repository lists, and TUNED labels.

## Limitations

- The measured false-positive rate is too high for CI. Most false positives come from generic path words, moved links, user templates, historical notes, and one manifest parse failure.
- A changed manifest that cannot be parsed should be treated as `UNVERIFIABLE`, not as evidence that something was removed. That fix is not in the frozen v4 ruleset.
- Path matching needs path-shaped tokens, not bare words such as `guide` or `events`.
- Version checks do not reliably scope a constraint to the package or extra a document describes.
- Recall is incomplete. Many stale claims are never extracted, so verification cannot catch them.
- The GitHub Action and pre-commit hooks are advisory only. Do not use them as blocking gates.
- The project is not production-ready and is not recommended for automated pull-request comments.

## Development

```sh
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m mypy src
```

On POSIX, use `.venv/bin/python` instead of `.venv\Scripts\python.exe`.

## License

MIT. See [LICENSE](LICENSE).
