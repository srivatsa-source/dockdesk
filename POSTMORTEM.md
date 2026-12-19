# DockDesk postmortem

## What DockDesk was

DockDesk was a deterministic linter for claims in documentation and agent instruction files. It extracted commands, flags, environment variables, file paths, links, version constraints, and config keys from Markdown, RST, and MDX; built a tree-sitter fact index from code and manifests; and tried to verify each claim with exact `file:line` evidence. It was intended to run locally, in pre-commit, in GitHub pull requests, and through MCP, with no LLM or network access by default. The v4 ruleset was frozen at tag `postgate-rules-frozen` before the final measurement.

## Method

The final measurement used the frozen v4 ruleset, not a tuned variant. The precision sample was `176` commits across `22` repositories (`8` commits per repository), run through the change-scoped `check --since` scanner. `15` commits produced findings. Every finding was exported to `eval/human_review.csv` and labeled by the agent; a separate `30`-row sample was second-labeled by Claude (AI), and no human labeled those rows.

Recall used `39` fresh verified cases across `23` repositories (untuned) plus `15` original Stage 10 cases across `6` repositories, which are labeled TUNED. Three external-URL cases were excluded from the in-scope recall denominator. The combined in-scope set was `51` cases.

The kill criteria were stated before the final measurement and recorded in `eval/postgate_step5_summary.json`: kill if untuned precision is below `90%` with `n >= 15` findings, or if in-scope recall is below `50%` with `n >= 30` cases. Precision failed the criterion; recall did not. The project was stopped after Step 5.

## Results

Per-commit precision is the number a PR bot would experience: the fraction of commits with findings that contain at least one true positive. Row-level precision is the fraction of individual findings that are true positives.

| View | n | Rate | Wilson 95% | Source |
|---|---:|---:|---|---|
| Per-commit, commits with findings | 3 / 15 | 20.00% | 7.05%-45.19% | `eval/postgate_per_commit_precision.json` |
| Row-level, all findings | 8 / 1676 | 0.48% | 0.24%-0.94% | `eval/postgate_step5_summary.json` |
| Row-level, non-parse-failure findings | 8 / 200 | 4.00% | 2.04%-7.69% | `eval/postgate_autopsy_summary.json` |
| Row-level, whole-PR rerun | 5 / 1666 | 0.30% | 0.13%-0.70% | `eval/postgate_autopsy_pr_rerun.json` |
| Deduped root causes | 3 / 24 | 12.50% | 4.34%-31.00% | `eval/postgate_since_fresh_label_stats.json` |
| Per-commit TP base rate | 3 / 176 | 1.70% | 0.58%-4.89% | `eval/postgate_per_commit_precision.json` |
| Per-commit false-alarm rate | 12 / 176 | 6.82% | 3.94%-11.54% | `eval/postgate_per_commit_precision.json` |
| Second-labeler check (Claude, AI) | 0 / 30 | 0.00% | 0.00%-11.4% | `eval/human_review_fp_sample_summary.json` |

Recall:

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

The dominant precision failure was one manifest parse failure: `simonw/llm` commit `3c9608d0ed` added a duplicate `[tool.setuptools.packages.find]` table, the new `pyproject.toml` failed to parse, and the scanner reported `1476` removed `llm` command rows. That is `1476` of the `1668` false-positive rows. Correct behavior is no finding and `UNVERIFIABLE` when a changed manifest cannot be parsed. This was not fixed.

The remaining `192` false positives were not random noise. They clustered into seven mechanisms: generic extensionless path stems (`67`), moved documentation links whose old basename appears inside the new relative link (`13`), completion-script flag literals whose implementations remain in code (`36`), sibling-package version scope (`7`), historical or deprecated context (`4`), user-template or example paths (`62`), and unrelated flag or environment collisions (`3`). Two examples are recorded for each group in `eval/postgate_autopsy_summary.json`.

## What worked

The deterministic core worked. It produced exact evidence, needed no model or network, and did find real removed paths and version constraints. The frozen run found `8` true-positive rows across `3` commits.

The time-travel benchmark worked as a diagnostic. It pinned real removal and rename commits, checked the parent commit, and separated extraction failure from verification failure. It showed that extraction, not verification, was the main recall bottleneck. Its numbers are TUNED.

The mutation check worked as a test of whether the harness could detect deliberately injected stale claims. It caught `5 / 5` constructed mutations (100.00%, Wilson 95% `56.55%-100.00%`) after one extraction fix (`eval/REPORT.md`). The result is TUNED and should not be read as field precision.

Performance root causing worked. Profiling showed `FactIndex.build` was `49.3%` of runtime on `sst/opencode` and `68.2%` on `vercel/ai` (`eval/perf.md`), which identified caching and early path filtering as the right optimization targets instead of guessing.

## What failed and why

Precision failed at every useful unit of analysis. Row-level precision was `8/1676 = 0.48%`; per-commit comment precision was `3/15 = 20.00%`; non-parse row-level precision was `8/200 = 4.00%`. The frozen rules were not close to a usable PR bot.

The main causes were structural, not labeling disputes. One parser failure produced most of the rows. Path matching accepted bare stems such as `guide`, `events`, and `deprecated` as if they were repository paths. Completion-script removal was treated as flag removal even when the flag remained implemented under its bare pflag name. User-repo templates, sample inputs, changelogs, migration notes, and sibling-package requirements were treated as current repo-root claims.

Recall passed the pre-registered `50%` kill bar, but it was modest and partly TUNED. Fresh in-scope recall was `27/39 = 69.23%` (untuned). Combined in-scope recall was `30/51 = 58.82%` once the TUNED Stage 10 cases were included. The frozen `--since` rerun on the TUNED 15-case Stage 10 set was `3/12 = 25.00%` in scope (`4/15 = 26.67%` all cases). Recall was still incomplete: many misses never became claims at all, so better verification rules could not recover them.

Earlier tuned results did not generalize. The Stage 4 `93.4%` error precision (`eval/REPORT.md`) was TUNED: the rules had been tuned on the Stage 3 false-positive sample. It was not a held-out estimate and did not survive the frozen fresh measurement.

## Base-rate argument

Real stale references are rare. In the `176`-commit sample, only `3` commits contained a true positive, a base rate of `3/176 = 1.70%`. For a PR comment to be `90%` precise at that base rate, the per-commit false-alarm rate must be at most about `0.19%`.

The measured false-alarm rate was `12/176 = 6.82%` when every pure false-positive commit is counted, or `11/176 = 6.25%` when the single parse-failure commit is excluded. Both are far above the rate needed for `90%` precision. The problem is not that the sample was unlucky; the alert rate is too high for the base rate.

## Second-labeler check (Claude, AI)

No human labeled these rows. The second labeler was Claude (AI), which reviewed the `30`-row sample in `eval/human_review_fp_sample.csv` without using the agent labels. The result was `29` FP, `1` UNCLEAR, and `0` TP. The Wilson 95% upper bound for the TP rate is `11.4%`.

The sample was clustered: `30` rows came from about `8` commits in `5` repositories. The rows are not independent observations, so the interval is only a rough check, not a replacement for the full sample.

Root cause groups in the second-labeler sample:

| Group | Rows |
|---|---:|
| Generic path stem or word | 14 |
| Moved documentation link suffix | 2 |
| Completion-script flag literal | 3 |
| User-repo template path | 7 |
| Historical or plugin-migration context | 3 |
| Runtime version scope, labeled UNCLEAR | 1 |
| Total | 30 |

The lesson is simple: path matching needs path-shaped tokens, not words. A bare `guide`, `events`, or `deprecated` is not a path claim. A filename that appears in a user template or an example directory is not a repo-root claim.

## What I would do differently

I would start with the per-commit base rate and the precision a PR comment needs, not with the number of rules I could write. I would treat parser failures as `UNVERIFIABLE` and never infer removals from an unparsed manifest. I would require path-shaped tokens and resolve them against the document's directory before reporting. I would separate current repo claims from templates, examples, changelogs, migration notes, and sibling-package requirements. I would scope version checks to the package or extra the document actually describes. I would freeze a small rule set, measure per-commit and row-level precision on a fresh held-out sample, and stop at the first pre-registered kill. I would not tune on the set I later report as held out.
