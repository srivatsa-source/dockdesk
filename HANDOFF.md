# DockDesk v4 — Agent Handoff

Last updated: 2026-12-18.

This file is the source of truth for what is actually done. Update it at the end of
every work session. Never claim a result here without the command that proves it.

## Current commit / publication state

- Local branch `main` is at `26acfaa` (the Step 5 eval-results commit) on top of frozen ruleset commit/tag `postgate-rules-frozen` (`d6c9454`); the four post-gate code commits since `f1c309d` are:
  - `464a841` — Action and pre-commit hooks advisory by default
  - `6bbece1` — remove agent-file recency staleness heuristic
  - `c06e9e6` — TUNED near-miss fixes for `version`, `cli_command`, token-set suggestions
  - `d6c9454` — diff-driven `--since` / `--staged` identifier scanner (no full `FactIndex` in this mode)
- The Step 6 eval-results commit touches only `eval/` and `HANDOFF.md`; the frozen ruleset is `postgate-rules-frozen` at `d6c9454`. Existing `rules-frozen` (`ee08d25`), `v3.3.0-legacy`, `round3-frozen`, `round3-measured`, and branch `legacy-v3` are untouched.
- Pushed to `origin/v4` and tag `postgate-rules-frozen` in the post-gate autopsy:
  ```
  To https://github.com/srivatsa-source/dockdesk.git
     f1c309d..26acfaa  HEAD -> v4
   * [new tag]         postgate-rules-frozen -> postgate-rules-frozen
  ```
  Remote verification: `refs/heads/v4` = `26acfaa91239207888f2a42707ccbc51f971f422`; `refs/tags/postgate-rules-frozen` = `d6c945455df67b0a48826e4ec0e583236fe7874e`. Nothing was pushed to `main`.
- Step 5 finished; Step 6 kill criteria applied; post-gate autopsy completed (analysis only). Stopped after Step 5: no Phase 3 and no new rules were added.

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

## Post-gate autopsy (analysis only)

- Scope: frozen ruleset untouched at `postgate-rules-frozen` (`d6c9454`); no `src/dockdesk` or rule changes; only analysis artifacts under `eval/` and this file.
- Manifest/doc parse failures: checked all `15` finding commits (`58` changed manifest old/new parses, `339` changed/finding docs). Sole failure is `simonw/llm 3c9608d0ed` new `pyproject.toml`: duplicate `[tool.setuptools.packages.find]` at lines `81` and `88`; `tomllib` error `Cannot declare ('tool', 'setuptools', 'packages', 'find') twice (at line 88, column 31)`. Old scripts `{'llm': 'llm.cli:cli'}` vs new `{}` produced `1476` `cli_command` rows. Correct behavior: no finding / `UNVERIFIABLE` (new manifest failed to parse); next commit `5126595472` reverts the duplicate and TOML parses. `0` doc parse failures. Artifact: `eval/postgate_autopsy_parse_failures.json`.
- `200` non-llm findings: `8` TP, `192` FP across `15` finding commits. Root-cause partition (`192` total):
  - `generic_extensionless_path_stem`: `67` (go-task guide latest `28`, next `28`, fastapi events `10`, python-sdk `deprecated` prose `1`)
  - `moved_doc_link_suffix`: `13` (python-sdk `220d362112` restructure; updated links resolve to existing moved targets)
  - `flag_implemented_literal_not_found`: `36` (go-task `72680fa43c`; `--silent 20`, `--cacert 8`, `--remote-cache-dir 8`; flags remain in `internal/flags/flags.go:145,172,173` as bare pflag names)
  - `runtime_version_scope`: `7` (pydantic-ai `5285ff99af` sibling harness packages unaffected by clai2 requires-python change)
  - `historical_deprecated_context`: `4` (python-sdk migration history `1`, commander deprecated `esm.mjs` `3`)
  - `example_template_path`: `62` (opencode user workflow template `55`, llm `setup.py` sample input `5`, commander example-local `jest.config.js` `2`)
  - `generic_flag_env_collision`: `3` (uv Docker `--progress` `1`, task schema `NODE_ENV` `2`)
- Hypothesis tests: (a) generic/ambiguous identifiers confirmed and dominant (`67` generic stem + `13` moved-link suffix + `3` collision + `36` flag-literal lookup misses); (b) moved-doc rename/updated links confirmed (`13` rows; old basename matches inside new relative link because path regex treats `/` and `.` as boundaries); (c) same-PR later doc update not confirmed: whole-PR rerun reduced `45` side-branch sample commits from `11` original findings to `1` surviving finding (`pre-commit` TP); pydantic `5285ff99af` `10` original (3 agent-TP + 7 FP) -> `0` at merge `521fa9948d` because the merged PR adds `src/pydantic_clai2/pyproject.toml` at `>=3.10` rather than changing `>=3.11`; next-10 first-parent check on all `15` finding commits found `15` doc-touching descendants, none same-PR, flagged lines unchanged at merge; (d) historical/example/context confirmed (`76/192`, including `62` example template + `4` historical + `3` flag/env collision + `7` sibling-package runtime scope).
- PR-level rerun: checked out full merge `M` in read-only analysis worktree and ran frozen scanner with `--since M^1` for all `45` side-branch sample commits across `9` repos (`0` errors): `11` original findings -> `1` (`pre-commit/pre-commit d3883ce7f7` TP survives). Combined sample after rerun: `1666` findings, `5` TP, `1661` FP, raw precision `5/1666 = 0.3001%` (Wilson 95% `0.1283%-0.7007%`), still far below `90%`. Artifacts: `eval/postgate_autopsy_pr_rerun.json`, `eval/postgate_autopsy_pr_rerun_rows.csv`, `eval/postgate_autopsy_topology.json`, `eval/postgate_autopsy_followup_commits.json`.
- Human-review sample: `eval/human_review_fp_sample.csv` has `30` deterministic random non-llm FP rows (seed `20261218`, pool `192`, sorted before sampling); columns omit `agent_label`, `agent_confidence`, `agent_notes`; `verdict` blank on all `30` rows.
- Fixability under 2 days: `116/192 = 60.42%` plausibly fixable (generic path stem `67`, flag literal lookup `36`, moved-link suffix `13`); `76/192 = 39.58%` inherent/context-dependent (example template `62`, runtime scope `7`, historical `4`, flag/env collision `3`). Even fixing all `1476` parse-failure rows plus all `116` bounded non-llm FPs leaves `8` TP / (`8` TP + `76` inherent FP) = `8/84 = 9.52%` raw precision, still below the `90%` kill threshold.
- **Autopsy recommendation: STOP and wait. No bounded retry.** Kill decision stands; frozen ruleset remains `postgate-rules-frozen` at `d6c9454`. Summary artifact: `eval/postgate_autopsy_summary.json`.

## Final verification

- `python -m pytest -o addopts="" -q` → `98 passed in 11.61s`
- `python -m ruff check .` → `All checks passed!`
- `python -m mypy src` → `Success: no issues found in 40 source files`
- `python -m dockdesk check . --fail-on never` → `0 error(s), 0 warning(s) across 2 doc file(s) in 0.33s`
