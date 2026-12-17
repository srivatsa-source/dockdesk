# DockDesk v4 — Agent Handoff

Last updated: 2026-12-17.

This file is the source of truth for what is actually done. Update it at the end of
every work session. Never claim a result here without the command that proves it.

## Current commit / publication state

- `HEAD` on `main`: `3e0124a` (ahead of `origin/main` by 19 commits; **not pushed**).
- `rules-frozen` tag remains untouched at `ee08d25`.
- `v3.3.0-legacy` tag and `legacy-v3` branch remain intact.

## Verifiably done (Stage 1–10)

| Item | Proof |
|---|---|
| Stages 1–9 core, integrations, & hardening | `ee08d25`, `eval/REPORT.md`, `eval/stage9.md` |
| Stage 10 Round 2 untuned (`rules-frozen`) & tuned | `eval/heldout2_untuned.md` (13/37 raw = 35.1%, 10/31 deduped = 32.3%), `eval/round2_postfix_findings.csv` (37 -> 22 after `9c862e5`) |
| Stage 10 human review sample | `eval/human_review.csv` (20 rows, blank `verdict`) |
| Stage 10 Round 3 (`TUNED` / in-sample) | `eval/heldout3_sample.csv` (11/109 pre-fix), `eval/heldout3_link_65_labeled.csv` (65/65 labeled: 2 TP, 63 FP), `eval/stage10_fixes.md` (`TUNED`: 1,028 -> 324 -> 256 -> 196; `link` 133 -> 65 -> 5; `11/12` & `2/5` link numbers are in-sample) |
| Stage 10 confidence tiers & advisory full audit | `src/dockdesk/verify/tiers.py`, `tests/test_tiers.py`, `action.yml` (`8f5bd79`) |
| Stage 10 time-travel recall & `--since` impact | `eval/stage10_timetravel.md`, `eval/time_travel_results.json` (`008e03f`: 3/13 full recall, 2/6 `--since` recall) |
| Stage 10 regression audit, perf fix, `actions/cache`, & `datasette` | `eval/stage10.md`, `3e0124a` (`vercel/ai` cold 32.21s -> 14.81s; `README.md` `actions/cache@v4` docs; `datasette` 1,377 claims / 0 default findings) |
| Test suite & coverage | `.venv\Scripts\python.exe -m pytest --cov=src\dockdesk\extract --cov=src\dockdesk\facts --cov=src\dockdesk\verify --cov-report=term-missing -q` -> **85 passed**, **90%** total coverage |
| Lint & types | `.venv\Scripts\python.exe -m ruff check .` -> clean; `.venv\Scripts\python.exe -m mypy src` -> 0 issues (38 files) |
| Self-check | `.venv\Scripts\dockdesk.exe check . --fail-on never` -> `0 error(s), 14 warning(s) across 2 doc file(s) in 0.62s (advisory)` |

## Remaining work (Phases 3–4 & final launch)

- Phase 2 end-to-end demo PR / MCP recording if needed before launch.
- Repo hygiene audit for any leftover v3 artifacts before `v4` branch publish.
- Phase 3: deterministic `--fix` / `--diff`, `symbol` and `route` rules, `agent-file` generation, `run-blocks` sandbox.
- Phase 4: mutation benchmark + `BENCHMARK.md`, optional `--judge`, full v4 `README.md` rewrite (replacing legacy v3 sections & env vars).
- Round-4 fresh held-out evaluation before promoting any rule condition to `error`.
