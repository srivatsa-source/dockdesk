# DockDesk v4 — Stage 10 Generalization Report

Summary of all Stage 10 measurements, general fixes, confidence tiers, regression-test coverage audit, and performance optimizations across commits `ee08d25`..`3e0124a`. Zero repo-specific rules were added.

---

## 1. Held-Out Round 2 (`eval/heldout2.lock.toml`) — Untuned vs Post-Fix

Measured on 8 unseen repos (`pallets/click`, `tiangolo/typer`, `encode/httpx`, `python-poetry/poetry`, `yargs/yargs`, `Textualize/textual`, `Aider-AI/aider`, `langchain-ai/langchain`) at frozen commit `ee08d25` (`rules-frozen`):

- **Untuned Baseline (`eval/heldout2_untuned.md`, `eval/heldout2_findings.csv`):**
  - Raw: **13 / 37 = 35.1%** (Wilson 95% CI `[21.8%, 51.2%]`)
  - Deduped: **10 / 31 = 32.3%** (Wilson 95% CI `[18.6%, 49.9%]`)
  - Per-rule raw: `link` `9/25` (36.0%: `broken_anchor` `7/8` = 87.5%, `broken_link` `2/17` = 11.8%), `version` `3/6` (50.0%), `cli_command` `1/3` (33.3%), `env_var` `0/2` (0.0%), `file_path` `0/1` (0.0%).
- **Post-Fix Tuned Run (`9c862e5`, `eval/round2_postfix_findings.csv` — tuned):**
  - General `link` fixes (`.html` source siblings, `pymdownx` snippet fragment scoping, `mkdocstrings` dotted symbol autorefs) reduced Round-2 non-strict findings from **37 -> 22** (`link` `25 -> 10`).

---

## 2. Human Review Sample (`eval/human_review.csv`)

Originally generated in `d325b75` as 20 randomly sampled Round-2 findings with a blank `verdict`. As of the Stage 10 Gate it is reset to the single `--since` true positive (Commander `CLIFORCE_COLOR`, `docs/help-in-depth.md:55`) with the `verdict` column left blank for independent labeling. The earlier 23-row sample (20 Round-2 + 3 low-confidence Round-3) is superseded; its labels remain in `eval/heldout2_findings.csv` and `eval/heldout3_link_65_labeled.csv`.

---

## 3. Round 3 (`eval/heldout3.lock.toml`) — TUNED (Used for Anchor & Link Fixes)

Evaluated on 8 repos (`psf/black`, `pypa/pip`, `pytest-dev/pytest`, `python/mypy`, `fastapi/fastapi`, `astral-sh/uv`, `vitejs/vite`, `go-task/task`). Note: Round 3 is now a **TUNED** set (`41381e6`, `1f4e164` were derived from `eval/heldout3_sample.csv`); only the pre-fix baseline (`5f4c550`, `05b7557`) preceded Round-3 rule edits, and post-fix sample precision (e.g., `11/12` on `broken_link`) is **in-sample / TUNED**, not held-out evidence.

| Round 3 Stage | Status | Non-Strict Findings | Notes |
|---|---|---:|---|
| Pre-fix baseline (`5f4c550`, `05b7557`) | Pre-Round-3-tuning snapshot (`n=109` sample) | 1,028 | Sample `11/109 = 10.1%` (`broken_link` `11/20 = 55.0%`, `broken_anchor` `0/20`, `cli_command` `0/7`, `cli_flag` `0/16`, `env_var` `0/20`, `file_path` `0/6`, `version` `0/20`) |
| Anchor fix (`41381e6`) | **TUNED (in-sample)** | 324 | `broken_anchor`: `704 -> 0` (20/20 sampled FPs fixed in-sample) |
| Link fix 2 (`1f4e164`) | **TUNED (in-sample)** | 256 | `broken_link`: `133 -> 65`; **in-sample** `11/12` (`91.7%`, 11/11 TPs retained, 8/9 FPs removed) |
| Link fix 3 (`heldout3_linkfix3_findings.csv`) | **TUNED (in-sample)** | 196 | Labeled all `65/65` remaining `link` findings (`2` TP, `63` FP: `36` `myst_label_with_slash`, `24` `i18n_dir_locale_fallback`, `3` low-conf `vendored_external_doc` in `human_review.csv`). Post-fix `link`: `65 -> 5` (`2` TP, `3` vendored FP; `in-sample / TUNED`) |

---

## 4. Confidence Tiers (`src/dockdesk/verify/tiers.py`, `eed4b04`, `05b7557`, `8f5bd79`)

Policy: only `(kind, condition)` pairs with `>= 90%` precision on non-tuning data emit `error`; all other conditions emit `warning` and output is tagged `(advisory)`. All runs, including change-scoped ones, are advisory by default: `action.yml` defaults to `--fail-on never` and `.pre-commit-hooks.yaml` runs `check --staged --fail-on never`.

| Condition | Non-Tuning TP / n | Precision | Tier |
|---|---:|---:|---|
| `link` / `broken_link` | 11 / 20 | 55.0% | `warning` |
| `link` / `broken_anchor` | 0 / 20 | 0.0% | `warning` |
| `cli_command` / `unknown_command` | 0 / 7 | 0.0% | `warning` |
| `cli_flag` / `unknown_flag` | 0 / 16 | 0.0% | `warning` |
| `env_var` / `unknown_env_var` | 0 / 20 | 0.0% | `warning` |
| `file_path` / `missing_path` | 0 / 6 | 0.0% | `warning` |
| `version` / `version_mismatch` | 0 / 20 | 0.0% | `warning` |
| `config_key`, `lockfile_mismatch` | unmeasured | — | `warning` |

---

## 5. Time-Travel Recall & `--since` Change-Impact (`eval/stage10_timetravel.md`, `008e03f`)

The first bench measured 13 hand-verified doc-fix parent commits (`httpie/cli`, `tj/commander.js`, `pallets/click`, `psf/black` in `eval/time_travel_cases.toml`). Part C replaced it with a 15-case bench that requires a locatable removal/rename commit; see `eval/stage10_gate.md` for the replacement rationale, the 15 commits, and every miss root cause.

Superseded original 13-case bench numbers (kept for history):

| Measure | Hits | n | Rate | Wilson 95% CI |
|---|---:|---:|---:|---|
| Claim extracted | 4 | 13 | 30.8% | `12.7%–57.6%` |
| Full-repo recall | 3 | 13 | 23.1% | `8.2%–50.3%` |
| `--since` impact selection | 3 | 6 | 50.0% | `18.8%–81.2%` |
| `--since` recall | 2 | 6 | 33.3% | `9.7%–70.0%` |

Main bottlenecks: extraction misses on inline `python path.py` / usage blocks / code comments (9/13 cases), and `--since` selection cannot match facts that were completely deleted unless an adjacent fact changed (or the changed doc itself is re-extracted).

---

## 6. Stage 9 Held-Out Regression Test Audit

Every Stage 9 held-out root cause (`eval/stage9.md` §3) mapped to its test and near-miss + TP coverage:

| Stage 9 Root Cause | Repo(s) | Regression Test | Status / Additions |
|---|---|---|---|
| Oversized root lockfile (`>512 KB` `bun.lock`) + nearest ancestor lockfile scoping | `cline/cline` | `tests/test_stage9_hardening.py::test_nested_lockfile_ancestor_scoping_and_large_bun_lock` | Covered (root valid `bun` near-miss + nested `npm` mismatch TP) |
| RST named hyperlink targets (`<contrib_>`), RST code blocks, changelog skip | `pallets/flask`, `simonw/datasette` | `tests/test_stage9_hardening.py::test_rst_blocks_named_refs_env_flags_and_changelog_skip` | Covered (`<contrib_>` & `changelog.rst` near-misses + `missing.rst` / `--unknown-rst-flag` TPs) |
| `click.Option([...])`, `yargs` boolean `--no-<opt>`, `@scope/cli` scoped binary, `yarn global` | `pallets/flask`, `gemini-cli`, `cline/cline` | `tests/test_stage9_hardening.py::test_setup_cfg_click_option_class_yargs_boolean_and_scoped_bin`, `test_hugo_shortcodes_shell_comments_and_script_env`, **added** `test_stage9_placeholder_env_vars_and_paired_cli_near_misses` | Added paired bogus-flag/bogus-bin TPs (`myhttp --bogus-opt`, `bun not-installed-bin`) |
| Shell `#` comments, `OUTPUT=$(...)`, `RUNTIME=node ./bench.sh`, `npm WARN`, wrapped tutorial lines | `cli/cli`, `honojs/hono`, `gemini-cli` | `tests/test_stage9_hardening.py::test_hugo_shortcodes_shell_comments_and_script_env` | Covered (`make # ...`, `OUTPUT=$(...)`, `npm WARN`, wrapped dir near-misses + missing Hugo file TP) |
| Generic placeholder env vars (`ENV_VAR`, `VAR_NAME`) & `"is defined in"` context | `cli/cli`, `gemini-cli` | **Added** `tests/test_stage9_hardening.py::test_stage9_placeholder_env_vars_and_paired_cli_near_misses` | Added missing near-miss fixture paired with `MISSING_APP_KEY` TP |
| Product-file fact cache invalidation when doc `env_var` claims change | All cached CI runs | **Added** `tests/test_stage9_hardening.py::test_product_file_fact_cache_survives_doc_env_var_edit` | Added regression guard in `3e0124a` |

---

## 7. Performance Analysis, `vercel/ai` Regression Fix, & `actions/cache`

### Why `vercel/ai` cold regressed from `11.80s` (Stage 5) to `32.21s` (Stage 9)

1. **`ThreadPoolExecutor(max_workers=8)` in `FactIndex.build` (`23.52s` vs `4.90s` warm page cache; `24.63s` vs `11.79s` sequential on `sst/opencode`):** Dispatching ~8,308 small JS/TS files across 8 threads created 8× tree-sitter `Parser` instances per language, ~8,909 Future wait cycles, severe Python GIL contention on `collect_nodes`, and uncoordinated concurrent NTFS reads during cold I/O.
2. **Verification syscalls & full inline markdown parsing (`5.72s` in Stage 9 profile):** `verify_link` issued `53,350` `nt._getfinalpathname()` syscalls via `Path.resolve()` (4.26s on `pydantic/pydantic-ai` alone) and `extract_heading_slugs` ran full inline tokenization across entire markdown files just to extract headings.
3. **Cache population & invalidation (`scope` keyed on `env_tokens`):** Tagging all ~8k product files with the `env_tokens` digest caused any `env_var` edit in docs to invalidate the entire code cache on CI restore, while populating ~8k empty `"[]"` rows serialized JSON unnecessarily.

### Fixes applied (`3e0124a`)

- Removed `ThreadPoolExecutor` from `FactIndex.build`; added compiled single-pass trigger regexes (`js_facts.py`, `python_facts.py`), zero-`Path` `is_non_product_path` + early skip before `read_bytes()` when `"env"` is inactive/empty, and `_fast_rel_posix`.
- Decoupled product-file cache `scope` (`base_scope`) from `non_product` `env_tokens` digest, plus `"[]"` fast-path in `LinkStore`.
- Switched `extract_heading_slugs` to block-only parse + inline parse strictly on headings; added `posixpath` `all_rel_set`/`dir_set` resolution in `verify_link` and `"/" not in path_part` guard before `_myst_labels`.
- Short-circuited empty `--staged` / `--since` runs before `Discovery` when no explicit `paths` are passed.
- Added `actions/cache@v4` workflow guidance for `.dockdesk/` in `README.md`.

### Post-fix Monorepo Timings & LOC (Windows 11, `.venv`)

| Repo | Source LOC (non-blank) | Files (Docs) | Cold (s) | Warm (s) | `--staged` no-op (s) | `--since HEAD~1` Cold CI (s) | `--since HEAD~1` Cached CI (s) | `.dockdesk/index.sqlite` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `vercel/ai` | 1,152,394 | 9,381 (438) | **14.81** | **2.52** | **0.68** | **18.11** | **3.46** | 2.50 MB |
| `pydantic/pydantic-ai` | 1,120,151 | 6,067 (540) | **24.79** | **5.30** | **0.78** | **15.80** | **4.01** | 5.95 MB |
| `sst/opencode` | 1,676,710 | 10,785 (747) | **34.37** | **9.10** | **0.71** | **39.07** | **13.50** | 16.75 MB |

- Compared against Stage 9 (`stage9.md`): `vercel/ai` cold dropped **32.21s -> 14.81s** (**2.17× faster**, near the Stage 5 warm-page-cache `11.80s` baseline even while writing SQLite caches), and `pydantic/pydantic-ai` warm dropped **8.46s -> 5.30s**.
- Note: All three monorepos are **1.12M–1.68M LOC** (11×–17× larger than the `< 100k LOC` target); all 15 `< 100k LOC` evaluation repos already meet `< 5s` cold and `< 1s` warm (`eval/stage9.md` §6; e.g. `simonw/datasette` warm = `0.67s`).

---

## 8. `simonw/datasette` Extraction-Jump Check

Re-verified at commit `3e0124a` against `.eval-cache/simonw__datasette` (`38` docs, `253` code files):
- **Claims:** `1,377` (up **3.16×** from pre-Stage-9 `436` via RST literal blocks and inline extraction).
- **Default findings:** **0 errors, 0 warnings** (`0` new FPs introduced by the 3.16× claim jump; `5.92s` cold / `0.67s` warm).
- **Strict-only findings (`3`, unchanged from `eval/heldout_results/simonw__datasette.json`):** 2 real undocumented env vars (`DATASETTE_PUBLISH_SECRET` in `datasette/cli.py:245`, `DISABLE_SPHINX_INLINE_TABS` in `docs/conf.py:40`) and 1 pre-existing Click help-text `--tar option to pass to Heroku, e.g. --tar=` quirk (`datasette/publish/heroku.py:36`).

---

## Verification Gate (`3e0124a`)

- `.venv\Scripts\python.exe -m pytest --cov=src\dockdesk\extract --cov=src\dockdesk\facts --cov=src\dockdesk\verify --cov-report=term-missing -q`: **85 passed**, **90% (`2,879` stmts, `277` miss)** total coverage (`extract/` 91%, `facts/` 91%, `verify/` 89%).
- `.venv\Scripts\python.exe -m ruff check .`: **All checks passed!**
- `.venv\Scripts\python.exe -m mypy src`: **Success: no issues found in 38 source files**.
