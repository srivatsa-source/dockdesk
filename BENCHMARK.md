# DockDesk benchmark

All numbers below come from files under `eval/`. Precision and recall are reported with `n` and Wilson 95% confidence intervals. Numbers marked TUNED are from sets that were used for tuning or from constructed checks; they are not held-out estimates.

## Precision

The precision sample is `176` commits across `22` repositories (`8` commits per repository) from the frozen v4 ruleset. The run is change-scoped (`check --since`) and uses the frozen tag `postgate-rules-frozen`.

| View | n | Rate | Wilson 95% | Source |
|---|---:|---:|---|---|
| Per-commit, commits with findings (PR-comment view) | 3 / 15 | 20.00% | 7.05%-45.19% | `eval/postgate_per_commit_precision.json` |
| Row-level, all findings | 8 / 1676 | 0.48% | 0.24%-0.94% | `eval/postgate_step5_summary.json` |
| Row-level, non-parse-failure findings | 8 / 200 | 4.00% | 2.04%-7.69% | `eval/postgate_autopsy_summary.json` |
| Row-level, whole-PR rerun | 5 / 1666 | 0.30% | 0.13%-0.70% | `eval/postgate_autopsy_pr_rerun.json` |
| Deduped root causes | 3 / 24 | 12.50% | 4.34%-31.00% | `eval/postgate_since_fresh_label_stats.json` |
| Per-commit TP base rate | 3 / 176 | 1.70% | 0.58%-4.89% | `eval/postgate_per_commit_precision.json` |
| Per-commit false-alarm rate, all pure-FP commits | 12 / 176 | 6.82% | 3.94%-11.54% | `eval/postgate_per_commit_precision.json` |
| Per-commit false-alarm rate, excluding parse failure | 11 / 176 | 6.25% | 3.53%-10.84% | `eval/postgate_per_commit_precision.json` |
| Second-labeler check (Claude, AI) | 0 / 30 | 0.00% | 0.00%-11.4% | `eval/human_review_fp_sample_summary.json` |

The row-level sample is dominated by one manifest parse failure: `simonw/llm` commit `3c9608d0ed` produced `1476` rows after a duplicate TOML table made the new `pyproject.toml` unparseable. That is `1476` of the `1668` false-positive rows. The non-parse row-level view removes that commit and reports `8 / 200 = 4.00%`.

Per-commit precision is the relevant view for a PR bot. Only `3` of the `15` commits with findings contained a true positive. The other `12` commits were pure false alarms. At the observed true-positive base rate of `3 / 176 = 1.70%`, a `90%` precise comment stream would need a false-alarm rate near `0.19%`; the measured rate was `12 / 176 = 6.82%` (or `11 / 176 = 6.25%` excluding the parse-failure commit).

Precision repositories (`22`): `Textualize/rich`, `astral-sh/uv`, `fastapi/fastapi`, `go-task/task`, `httpie/cli`, `mitmproxy/mitmproxy`, `modelcontextprotocol/python-sdk`, `modelcontextprotocol/typescript-sdk`, `openai/openai-agents-python`, `pallets/click`, `pre-commit/pre-commit`, `psf/black`, `pydantic/pydantic-ai`, `pypa/pip`, `pytest-dev/pytest`, `python/mypy`, `simonw/datasette`, `simonw/llm`, `sst/opencode`, `tj/commander.js`, `vercel/ai`, `vitejs/vite`.

## Recall

Fresh cases are untuned. Stage 10 cases are TUNED. External-URL cases were excluded from the in-scope denominator: `TT04`, `TT10`, and `TT15`.

| Set | Case set | Ruleset commit | n | Rate | Wilson 95% | Label | Status | Source |
|---|---|---:|---:|---|---|---|---|---|
| Fresh, in scope | Fresh post-gate verified cases | `d6c9454` | 27 / 39 | 69.23% | 53.58%-81.43% | untuned | current | `eval/postgate_step5_summary.json` |
| Fresh, all cases | Fresh post-gate verified cases | `d6c9454` | 27 / 39 | 69.23% | 53.58%-81.43% | untuned | current | `eval/postgate_step5_summary.json` |
| Original Stage 10, in scope (`--since`) | Stage 10 TT01-TT15 (12 in scope) | `d6c9454` | 3 / 12 | 25.00% | 8.89%-53.23% | TUNED | current frozen rerun | `eval/postgate_tt_tuned_results.json` |
| Original Stage 10, all cases (`--since`) | Stage 10 TT01-TT15 | `d6c9454` | 4 / 15 | 26.67% | 10.90%-51.95% | TUNED | current frozen rerun | `eval/postgate_tt_tuned_results.json` |
| Combined, in scope | Fresh + Stage 10 in scope | `d6c9454` | 30 / 51 | 58.82% | 45.17%-71.25% | mixed | current | `eval/postgate_step5_summary.json` |
| Time-travel, full-repo | 13-case Stage 10 bench | `008e03f` | 3 / 13 | 23.08% | 8.2%-50.3% | TUNED | SUPERSEDED by 15-case bench | `eval/stage10_timetravel.md` |
| Time-travel, `--since` | 13-case Stage 10 bench (6 cases with locatable removal) | `008e03f` | 2 / 6 | 33.33% | 9.7%-70.0% | TUNED | SUPERSEDED by 15-case bench | `eval/stage10_timetravel.md` |
| Time-travel, full-repo | 15-case Stage 10 bench | `97a9231` | 7 / 15 | 46.67% | 24.8%-69.9% | TUNED | pre-freeze; not rerun after freeze | `eval/stage10_tt_since_results.json` |
| Time-travel, `--since` | 15-case Stage 10 bench | `97a9231` | 5 / 15 | 33.33% | 15.2%-58.3% | TUNED | SUPERSEDED by frozen rerun | `eval/stage10_tt_since_results.json` |

Reconciliation: `3/13` and `2/6` come from the superseded 13-case Stage 10 bench (`008e03f`); only 6 of its 13 cases had a locatable removal/rename commit, and the set was replaced by the 15-case bench. `7/15` (full-repo) and `5/15` (`--since`) are the pre-freeze 15-case numbers measured at `97a9231`; that 15-case set is TUNED. The frozen rerun at `d6c9454` is the current `--since` result: `4/15` all cases, which includes the caught external-URL case `TT10`, and `3/12` in scope after excluding external-URL cases `TT04`, `TT10`, and `TT15`. The 15-case full-repo mode was not rerun after the freeze.

Fresh recall repositories (`23`): `BurntSushi/ripgrep`, `axios/axios`, `clap-rs/clap`, `encode/starlette`, `encode/uvicorn`, `expressjs/express`, `gin-gonic/gin`, `koajs/koa`, `labstack/echo`, `moment/moment`, `psf/requests`, `pypa/packaging`, `pypa/setuptools`, `pypa/twine`, `pypa/virtualenv`, `pytest-dev/pluggy`, `python-attrs/attrs`, `python-hyper/h11`, `python-jsonschema/jsonschema`, `python-telegram-bot/python-telegram-bot`, `spf13/cobra`, `urfave/cli`, `urllib3/urllib3`.

TUNED recall repositories (`6`): `httpie/cli`, `openai/openai-agents-python`, `pallets/click`, `psf/black`, `pydantic/pydantic-ai`, `vercel/ai`.

## TUNED time-travel and mutation checks

The time-travel numbers and the superseded/pre-freeze reconciliation are in the Recall table above. Current frozen result: `4/15` all cases (`3/12` in scope), both TUNED, from `eval/postgate_tt_tuned_results.json`.

The constructed mutation check caught `5 / 5` injected stale claims (100.00%, Wilson 95% `56.55%-100.00%`) after one extraction fix. The check is TUNED and does not estimate field precision. Source: `eval/REPORT.md`.

## Second-labeler check (Claude, AI)

`eval/human_review_fp_sample.csv` contains `30` rows from a second-labeler check by Claude (AI). No human labeled these rows. The second labeler worked without using the agent labels. Result: `29` FP, `1` UNCLEAR, `0` TP. The Wilson 95% upper bound for the TP rate is `11.4%`.

The rows come from `8` commits in `5` repositories, so they are clustered and not independent. Root cause groups: generic path stem or word `14`, moved documentation link suffix `2`, completion-script flag literal `3`, user-repo template path `7`, historical or plugin-migration context `3`, runtime version scope `1` (the UNCLEAR row). Source: `eval/human_review_fp_sample_summary.json`.

## Artifacts

- `eval/postgate_step5_summary.json`: frozen precision and recall, kill criteria.
- `eval/postgate_per_commit_precision.json`: per-commit precision, base rate, false-alarm rate.
- `eval/postgate_autopsy_summary.json`: root-cause partition and parse-failure audit.
- `eval/postgate_autopsy_pr_rerun.json`: whole-PR rerun.
- `eval/postgate_since_fresh_label_stats.json`: row-level labels and deduped precision.
- `eval/postgate_tt_fresh_results.json`: fresh recall run.
- `eval/postgate_tt_tuned_results.json`: TUNED Stage 10 recall run at frozen commit `d6c9454`.
- `eval/stage10_timetravel.md`: superseded 13-case Stage 10 time-travel bench at `008e03f`.
- `eval/stage10_tt_since_results.json`: pre-freeze 15-case Stage 10 time-travel bench at `97a9231`.
- `eval/human_review_fp_sample.csv`: 30-row second-labeler sample (Claude, AI; no human labeled it).
- `eval/human_review_fp_sample_summary.json`: sample counts and clustering caveat.
