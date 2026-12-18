# DockDesk v4 — Agent Handoff

Last updated: 2026-12-18.

This file is the source of truth for what is actually done. Update it at the end of
every work session. Never claim a result here without the command that proves it.

## Current commit / publication state

- Local branch `main` is at the Step 5 eval-results commit on top of frozen ruleset commit/tag `postgate-rules-frozen` (`d6c9454`); the four post-gate code commits since `f1c309d` are:
  - `464a841` — Action and pre-commit hooks advisory by default
  - `6bbece1` — remove agent-file recency staleness heuristic
  - `c06e9e6` — TUNED near-miss fixes for `version`, `cli_command`, token-set suggestions
  - `d6c9454` — diff-driven `--since` / `--staged` identifier scanner (no full `FactIndex` in this mode)
- The Step 6 eval-results commit touches only `eval/` and `HANDOFF.md`; the frozen ruleset is `postgate-rules-frozen` at `d6c9454`. Existing `rules-frozen` (`ee08d25`), `v3.3.0-legacy`, `round3-frozen`, `round3-measured`, and branch `legacy-v3` are untouched.
- Only through `f1c309d` was pushed to `origin/v4`; the four post-gate commits and tag were not pushed. Nothing was pushed to `main`.
- Step 5 finished; Step 6 kill criteria applied. Stopped after Step 5: no Phase 3 and no new rules were added.

## Post-gate remediation (Steps 1–4)

| Item | Proof |
|---|---|
| Step 1: advisory Action/pre-commit defaults | `464a841`, `action.yml`, `.pre-commit-hooks.yaml`, `tests/test_postgate_remediation.py`; default `--fail-on never` |
| Step 2: delete agent-staleness heuristic | `6bbece1`, `tests/test_phase2_integrations.py`, `tests/test_stage9_hardening.py` |
| Step 3: TUNED near-miss fixes (5 FP classes) | `c06e9e6`, `tests/test_postgate_remediation.py`; project-subject gating for `version`, external-binary UNVERIFIABLE for `cli_command`, token-set suggestions before edit distance |
| Step 4: diff-driven `--since` / `--staged` | `d6c9454`, `src/dockdesk/diff_since.py`; `vercel/ai` `1.30s`/`1.23s`, `pydantic-ai` `1.02s`/`1.06s`, `sst/opencode` `1.12s`/`1.19s` for `HEAD`/`HEAD~1` (`GIT_NO_LAZY_FETCH=1`, target `< 3s`), `0` findings |
| Rules frozen | `git rev-parse postgate-rules-frozen` → `d6c945455df67b0a48826e4ec0e583236fe7874e` |

## Step 5a — fresh untuned precision sample

- Sample: `eval/postgate_since_fresh_commits.json` has `176` commits across `22` repos (`8` per repo); categories `path=158`, `flag=8`, `env=5`, `script=3`, `version=3`.
- Frozen `--since` run: `eval/postgate_since_fresh_run.py`, summary `eval/postgate_since_fresh_summary.json`; `15` commits produced findings; `8` worktree errors recorded on `modelcontextprotocol/typescript-sdk` and skipped; `1676` findings total across `10` repos.
- Findings by kind: `cli_command=1476`, `link=80`, `file_path=70`, `cli_flag=37`, `version=11`, `env_var=2`; all severity `warning`.
- Every finding was exported to `eval/human_review.csv` with `verdict` blank for user labeling and independent agent labels in `agent_label` / `agent_confidence` / `agent_notes`; `eval/postgate_agent_label.py` produced agent labels: `8 TP`, `1668 FP`.
- Raw precision: `8/1676 = 0.48%` (Wilson 95% `0.24%-0.94%`). Deduped root causes: `3/24 = 12.50%` (Wilson 95% `4.34%-31.00%`). Stats: `eval/postgate_since_fresh_label_stats.json`.
- TP rows: `openai/openai-agents-python` `12ce34d843` (4 rows, removed `examples/sandbox/extensions/runloop/runner.py`), `pydantic/pydantic-ai` `5285ff99af` (3 rows, removed Python `>=3.11` constraint), `pre-commit/pre-commit` `d3883ce7f7` (1 row, removed `pre_commit/languages/all.py`).
- Dominant FP source: `simonw/llm` `3c9608d0ed` recorded `1476` findings from a duplicate `[tool.setuptools.packages.find]` block causing invalid TOML and a false removed-script report; all rows, messages, and agent notes are in `eval/human_review.csv` and `eval/postgate_since_fresh_label_stats.json`.

## Step 5b — recall on fresh verified cases

- Fresh verified cases: `39` independently audited cases across `23` repos in `eval/postgate_tt_fresh_verified.json` (excavated from doc-fix commits + deletion commits; `eval/postgate_tt_fresh_excluded.json` records `34` rejected candidates and reasons).
- Frozen rerun: `eval/postgate_tt_fresh_rerun.py` → `eval/postgate_tt_fresh_results.json`: fresh in-scope recall `27/39 = 69.2%` (Wilson 95% `53.6%-81.4%`).
- Original `15` Stage 10 cases remain `TUNED` (`eval/postgate_tt_tuned_rerun.py` → `eval/postgate_tt_tuned_results.json`): tuned all `4/15 = 26.7%` (Wilson 95% `10.9%-52.0%`); tuned in-scope `3/12 = 25.0%` (Wilson 95% `8.9%-53.2%`).
- Combined in-scope recall: `30/51 = 58.8%` (Wilson 95% `45.2%-71.2%`); total verified cases `54` (`39` fresh + `15` TUNED), in-scope `51`.
- External-URL cases excluded as out of scope: original TUNED `TT04`, `TT10`, `TT15` (listed in `eval/postgate_tt_tuned_results.json` and verified summary); fresh verified set has `0` external-URL cases. Raw external-URL candidate lines skipped during mining: `432` across `eval/postgate_tt_full_excluded.json` (1), `eval/postgate_tt_fresh_cases_c_excluded.json` (3), `eval/postgate_tt_fresh_cases_d_excluded.json` (428).

## Step 6 — kill criteria and decision

- Stated up front: kill if untuned precision `< 90%` (`n >= 15` findings) or in-scope recall `< 50%` (`n >= 30`).
- Precision criterion **FAILS**: raw `8/1676 = 0.48%`, `n = 1676 >= 15`; deduped `3/24 = 12.50%`.
- Recall criterion does **not** trigger: combined in-scope `30/51 = 58.8%`, `n = 51 >= 30`.
- **Decision: KILL after Step 5.** Precision criterion is deterministically below `90%`; no new rules, no Phase 3, no promotion. Frozen ruleset remains `postgate-rules-frozen` at `d6c9454`.
- Summary artifact: `eval/postgate_step5_summary.json`.

## Final verification

- `python -m pytest -o addopts="" -q` → `98 passed in 18.51s`
- `python -m ruff check .` → `All checks passed!`
- `python -m mypy src` → `Success: no issues found in 40 source files`
- `python -m dockdesk check . --fail-on never` → `0 error(s), 0 warning(s) across 2 doc file(s)`
