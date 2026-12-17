# DockDesk v4 — Agent Handoff

Last updated: 2026-12-17.

This file is the source of truth for what is actually done. Update it at the end of
every work session. Never claim a result here without the command that proves it.

## Current commit / publication state

- `HEAD` on `main`: Stage 10 Gate Parts A–C complete; gate-report commit `5652bc4` plus this HANDOFF update, all pushed to `origin/v4` (`main` stays unpushed until ready; see `git log -1` for exact HEAD).
- `rules-frozen` tag remains untouched at `ee08d25`.
- `v3.3.0-legacy` tag and `legacy-v3` branch remain intact.

## Verifiably done (Stage 1–10 Gate Parts A–C)

| Item | Proof |
|---|---|
| Stages 1–9 core, integrations, & hardening | `ee08d25`, `eval/REPORT.md`, `eval/stage9.md` |
| Stage 10 Round 2 untuned (`rules-frozen`) & tuned | `eval/heldout2_untuned.md` (13/37 raw = 35.1%, 10/31 deduped = 32.3%), `eval/round2_postfix_findings.csv` |
| Stage 10 human review sample | `eval/human_review.csv` (`1` row, blank `verdict`: the `--since` TP Commander `CLIFORCE_COLOR` at `docs/help-in-depth.md:55`) |
| Part A Housekeeping | `5fbbc6c` pushed to `origin/v4`: relabeled Round 3 `TUNED`, dogfood `0` findings (`agent_file` skips `_DOC_EVIDENCE_EXTS`, `README.md`/`AGENTS.md` updated), `verify/` coverage `90.4%` (`972/1075`) |
| Part B Round-3 65 links labeled & Fix 3 (`TUNED`) | `eval/heldout3_link_65_labeled.csv` (`2 TP, 63 FP`), `97a9231` (MyST slash labels + i18n `en/` fallback), `eval/heldout3_linkfix3_findings.csv` (`256 -> 196` non-strict warnings; `link` `65 -> 5` = `2/5` `TUNED`) |
| Part C Step 6 Time-Travel (`--since` recall) | `eval/stage10_tt_since_bench.py`, `eval/stage10_tt_since_results.json` (`15` verified stale cases / `6` repos): `--since` recall `5/15 = 33.3%` (`15.2%–58.3%`), full recall `7/15 = 46.7%` (`24.8%–69.9%`); all misses root-caused in `eval/stage10_gate.md` |
| Part C Step 7 `--since` precision (untuned `97a9231`) | `eval/stage10_since_precision_run.py`, `eval/stage10_since_precision.csv` (`68` ordinary commits / `8` repos): original 42 = `0` findings (`n=0`); added 26 = `22/26` zero-finding, raw `1/8 = 12.5%` (`2.2%–47.1%`), deduped `1/5 = 20.0%` (`3.6%–62.4%`); `0` rules promoted to `error` |
| Confidence tiers & advisory full audit | `src/dockdesk/verify/tiers.py`, `tests/test_tiers.py`, `action.yml` |
| Perf & `datasette` check | `eval/stage10.md` (`vercel/ai` cold `32.21s -> 14.81s`; `datasette` `1,377` claims / `0` default findings) |
| Test suite, lint, types, self-check | Re-verified this session: `pytest -o addopts="" -q` → `88 passed`; `ruff check .` → `All checks passed!`; `mypy src` → `Success: no issues found in 38 source files`; `python -m dockdesk check . --fail-on never` → `0 error(s), 0 warning(s) across 2 doc file(s) in 0.57s` |

## Next — Pending User Go-Ahead (Part D, steps 8–12)

Stopped at the Part C Gate per instructions. Do NOT start Part D or Phase 3 until user approves:
- Step 8: Rebuild `--since` as diff-driven (target `< 3s` cold on `vercel/ai`, `pydantic-ai`, `opencode`; no Step 6/7 regression).
- Step 9: Profile warm full-repo runs by phase.
- Step 10: Fresh Round 4 (8 new repos, tagged before running, untuned precision with `n >= 20` promotion check).
- Step 11: Measure Linux runner timings (`ubuntu-latest` / WSL / Docker) vs Windows.
- Step 12: Code-side mutation check on `simonw/datasette`.
