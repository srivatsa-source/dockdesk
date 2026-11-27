# DockDesk v4 Real-Repo Evaluation Report

## 1. Target Repositories & Pinned SHAs

All 13 repositories in [eval/repos.lock.toml](repos.lock.toml) were shallow-cloned read-only into `.eval-cache/` and evaluated statically at their pinned `HEAD` SHAs (date: `2026-11-26`).

| Group | Repo | Branch | Pinned SHA | Focus |
|---|---|---|---|---|
| A | `pydantic/pydantic-ai` | `main` | `9ce8f5d35ec9be69d7cbd58a8bff36dd146a1123` | `AGENTS.md`, `CLAUDE.md`, `cli_command`, `file_path`, `env_var` |
| A | `openai/openai-agents-python` | `main` | `6afdd47b4fab14d61e0e6f7c002e6ec9b36fcd71` | `AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md`, `env_var` |
| A | `modelcontextprotocol/python-sdk` | `main` | `77001c96f9507be0f4d009b83210a384a5e08bda` | `AGENTS.md`, `CLAUDE.md`, `cli_command`, `cli_flag` |
| A | `simonw/llm` | `main` | `46f0461d9b1ea9e898cac8a1d7333ab9bc6c8f7f` | `AGENTS.md`, rich Click CLI docs & Sphinx/MyST targets |
| A | `mitmproxy/mitmproxy` | `main` | `046618526875cad96d23043bef78b3ffd422b033` | `AGENTS.md`, large argparse CLI surface |
| B | `modelcontextprotocol/typescript-sdk` | `main` | `5ee54ee30ddc00a914a3d981880f87fdce0e6246` | JS/TS fact extractors, `package.json` scripts |
| B | `vercel/ai` | `main` | `0411a13df36b20bf6c67c82c1056e99d0e48257b` | Large JS/TS monorepo, `AGENTS.md`, `engines.node` |
| B | `sst/opencode` | `dev` | `dc390b6a040ed9ea241599f25f51ddfd8a61734e` | Large multilingual MDX docs + JS/TS workspace |
| B | `tj/commander.js` | `master` | `a5a7dc084d4d2b7932e85ca049c5204e50a2c721` | Classic JS CLI library, README flags & Chinese TOC |
| C | `httpie/cli` | `master` | `5b604c37c6c67e18e7c3e9aee6c88a8c22b98345` | Classic Python CLI (`parse_known_args`, `setup.cfg`) |
| C | `pre-commit/pre-commit` | `main` | `ba5c4209a6d561b0dff5db24620778d2133d068e` | Classic Python CLI, argparse helpers |
| C | `Textualize/rich` | `main` | `3a109ccdffe5b2d0e30684a304fbd388e99ce57b` | `version` (`requires-python`) & Sphinx RST docs |
| D | `srivatsa-source/dockdesk` | `main` | `e39e1dbaa4c6d4bf0f23bd95278ef6c08fd3afb1` | Dogfood (v3 README against v4 codebase) |

---

## 2. Stage 2 Crash-Free Harness Summary (Baseline `d9a4719`)

[eval/run.py](run.py) completed across all 13 repos with **0 crashes and 0 timeouts** (`eval/results/errors.json` = `[]`) in baseline commit `d9a4719`:

| Repo | Files (Docs) | Claims | Errors | Warnings | Strict-Only | Cold (s) | Warm (s) | Peak MB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `pydantic/pydantic-ai` | 6,066 (540) | 9,506 | 384 | 0 | 278 | 63.17 | 31.38 | 80.1 |
| `openai/openai-agents-python` | 1,557 (446) | 1,824 | 135 | 0 | 177 | 22.69 | 9.01 | 67.6 |
| `modelcontextprotocol/python-sdk` | 1,052 (113) | 1,474 | 106 | 0 | 27 | 12.08 | 3.38 | 47.2 |
| `simonw/llm` | 116 (30) | 1,307 | 185 | 0 | 32 | 1.99 | 1.00 | 44.8 |
| `mitmproxy/mitmproxy` | 927 (78) | 136 | 33 | 0 | 49 | 10.29 | 1.80 | 70.1 |
| `modelcontextprotocol/typescript-sdk` | 1,200 (107) | 652 | 56 | 0 | 28 | 15.15 | 3.52 | 52.6 |
| `vercel/ai` | 9,380 (438) | 763 | 84 | 0 | 123 | 33.22 | 15.54 | 78.7 |
| `sst/opencode` | 10,784 (747) | 28,593 | 8,651 | 0 | 233 | 84.21 | 58.17 | 183.2 |
| `tj/commander.js` | 193 (12) | 235 | 7 | 0 | 132 | 0.81 | 0.74 | 42.4 |
| `httpie/cli` | 202 (17) | 201 | 4 | 0 | 61 | 0.71 | 0.54 | 40.2 |
| `pre-commit/pre-commit` | 176 (2) | 4 | 1 | 0 | 78 | 0.50 | 0.34 | 38.3 |
| `Textualize/rich` | 494 (86) | 11 | 3 | 0 | 23 | 0.94 | 0.85 | 41.1 |
| `srivatsa-source/dockdesk` | 50 (1) | 97 | 37 | 0 | 16 | 0.25 | 0.20 | 38.8 |

*Operational note:* Across later re-runs on Windows immediately following a host reboot (completely uncached NTFS blocks), `sst/opencode` exceeded the 120s cold timeout on initial cold I/O twice before completing cleanly in `27.90s` cold / `27.39s` warm once filesystem metadata was warm (`errors.json` = `[]`).

---

## 3. Stage 3 Baseline Precision & `UNCLEAR` / Low-Confidence Items (`617ded4`)

Baseline sampling (`seed=42`, up to 30 `error` and 10 `warning` per repo; 415 findings sampled, 5 marked `UNCLEAR`) measured **14.5% error precision** (`41 TP, 241 FP, 3 UNCLEAR, n=282`) and **17.2% strict-only warning precision** (`22 TP, 106 FP, 2 UNCLEAR, n=128`):

| Severity | Rule | TP | FP | UNCLEAR | n (TP+FP) | Precision | Stage 3 Status |
|---|---|---:|---:|---:|---:|---:|---|
| `error` | `cli_command` | 7 | 60 | 1 | 67 | 10.4% | FAIL (`<80%, n>=10`) |
| `error` | `cli_flag` | 8 | 3 | 0 | 11 | 72.7% | FAIL (`<80%, n>=10`) |
| `error` | `config_key` | 0 | 52 | 0 | 52 | 0.0% | FAIL (`<80%, n>=10`) |
| `error` | `env_var` | 10 | 50 | 2 | 60 | 16.7% | FAIL (`<80%, n>=10`) |
| `error` | `file_path` | 6 | 46 | 0 | 52 | 11.5% | FAIL (`<80%, n>=10`) |
| `error` | `link` | 10 | 21 | 0 | 31 | 32.3% | FAIL (`<80%, n>=10`) |
| `error` | `version` | 0 | 9 | 0 | 9 | 0.0% | ok (`n<10`) |
| `warning` | `cli_flag` | 7 | 63 | 2 | 70 | 10.0% | n/a |
| `warning` | `env_var` | 15 | 43 | 0 | 58 | 25.9% | n/a |

**Stage 3 `UNCLEAR` / Low-Confidence Items (`5`):**
- `pydantic/pydantic-ai` `clai/README.md:90` (`error` `cli_command`): `clai web` — later resolved as runtime handler / test script noise during Stage 4.
- `mitmproxy/mitmproxy` `mitmproxy/platform/windows.py:555` & `mitmproxy/tools/cmdline.py:16` (`warning` `cli_flag`): strict warnings on internal/option builder helpers.
- `sst/opencode` `services/site/src/docs/v1/content/da/cli.mdx:571` (`OPENCODE_EXPERIMENTAL_DISABLE_FILEWATCHER`) & `ja/cli.mdx:576` (`OPENCODE_EXPERIMENTAL_PARALLEL`) (`error` `env_var`): dynamic experimental feature flags.

---

## 4. Stage 4 False-Positive Triage & General Fixes

All **241** Stage 3 sampled error FPs grouped by root cause (`git show 617ded4:eval/findings.csv`) and the general fixes applied in commit `5abe960` (plus `$ENV_VAR` recall fix after Stage 5):

| Root Cause Group | Stage 3 Error FPs | General Fix Applied |
|---|---:|---|
| `overbroad_config_key_overlap` | 52 | Required snippet hint to match a known config filename on token boundary in `config_key.py`; expanded third-party block keys (`mcpServers`, `$schema`, etc.); excluded `~/` snippets; narrowed `CONFIG_CLASS_RE`/`CONFIG_TYPE_RE` to `(Config\|Settings)$` in `python_facts.py` / `js_facts.py`. |
| `flag_value_as_subcommand` / `prompt_as_subcommand` / `forwarded_pip_flag` | 35 | Fixed `_parse_cli_invocation` in `markdown.py`: reject placeholders, require exact-case lowercase CLI invocation tokens (ignoring prose like `LLM can`), scan immediate subcommand before options, stop flag extraction on forwarded `python -m pip` / `uv` commands. |
| `tutorial_or_runtime_path` / `home_dir_path` / `cross_repo_ref` / `url_or_example_pattern` | 36 | Excluded `~/`, `../`, `__snapshots__`, URL/glob pattern lines (`_PATTERN_EXAMPLE_LINE_RE`), and tutorial example blocks (`_TUTORIAL_PATH_LINE_RE`); fixed directory suffix matching, disallowed bare filename/dotdir fuzzy matches, and checked parent-dir similarity on generic stems (`SKILL.md`). |
| `env_indirection_missed` / `external_or_example_env` / `posix_or_sdk_env` / `code_constant_not_env` / `shell_script_var` / `negated_claim` | 40 | Added constant-string env resolution, `BaseSettings` / `process.env[expr]` -> `dynamic_env`, Click `envvar=`, JS `environmentVariableName`/`envVar`; ignored standalone `PID=$!`, negated sentences (`_ENV_NEGATION_OR_ERR_RE`), and table-cell FPs; narrowed `_close_env_match` (`cutoff=0.84`, suffix guard, word-count/tail check); downgraded unmatched vars when `has_dynamic_env` is true. |
| `vitepress_include_directive` / `mkdocs_i18n_relative_path` / `framework_doc_route` / `generated_api_docs` | 21 | Implemented recursive VitePress `<!--@include: ...-->` slug resolution, `--` -> `-` slug collapse under `.vitepress`, Nextra/Fumadocs numeric-prefix resolution, `public/` static root, `mkdocs-static-i18n` fallback, `api/` -> `UNVERIFIABLE` under `typedoc.base.json`, MyST `(target)=` targets, and Unicode combining mark preservation. |
| `cli_command` (`builtin_or_bin` / `argparse_choices` / `click_group` / `custom_cli` / `helper_wrapper`) | 16 | Indexed `package.json` `dependencies`/`devDependencies` as `script_bin` in `manifests.py`, `add_argument('command', choices=...)`, `@cli.group`, dynamic `.command(...)`/`add_parser` -> `dynamic_cli`, and expanded `NPM_BUILTINS`. |
| `monorepo_relative_path` | 10 | Fixed package/example subdir path resolution and sibling-relative checks. |
| `historical_context` | 12 | Skipped `CHANGELOG*`/`RELEASES*`/`HISTORY*` files (`_CHANGELOG_FILE_RE`) for code-claim extraction. |
| `version` (`version_major_vs_patch_pin`, `pyenv_pin_is_not_min_version`, `subpackage_version`, `prose_misparse`) | 9 | Deprioritized `.python-version`/`.nvmrc`/`.node-version` when non-pin manifests exist; compared major version; ignored `_DOC_SITE_DIR_NAMES` & deep subpackages; tightened prose window to 28/36 chars. |
| `cli_flag` (`typer_annotated_option_missed` + React `version()`) | 2 | Added `Annotated[..., typer.Option]`, non-decorator `click.option(...)`, `make_parser(...)`; fixed false `.version()` extraction in `js_facts.py`. |
| `strict` warning noise (`warning` triage) | — | Filtered non-product paths (`is_non_product_path` in `treesitter.py`), standard OS/CI prefixes, `len <= 3`, and prose `--flag` mentions in `strict.py`. |

**Recall / Regression Guard:** Added 12 regression tests in [tests/test_stage4_regressions.py](../tests/test_stage4_regressions.py) pairing FP near-misses with positive TP cases (`43/43` unit & fixture tests passing alongside `ruff` and `mypy`). Across the 13 repos, total emitted errors dropped by **98.5%** (`9,628 -> 149`).

---

## 5. Stage 4 Before & After Precision (`eval/precision.md`)

Sampling the Stage 4 output (`178` rows with `seed=42`, up to `30` errors and `10` warnings per repo across all 13 repos) yielded **93.4% `error` precision** (`71 TP, 5 FP, 0 UNCLEAR`), exceeding the `>= 90%` target with **0 failing rules** (`>= 80%` for all rules with `n >= 10`):

| Stage | Severity | Total Findings | Sampled (TP+FP) | TP | FP | UNCLEAR | Precision |
|---|---|---:|---:|---:|---:|---:|---:|
| Stage 3 (Baseline) | `error` | 9,628 | 282 | 41 | 241 | 3 | **14.5%** |
| Stage 4 (Final) | `error` | 149 | 76 | 71 | 5 | 0 | **93.4%** |
| Stage 3 (Baseline) | `warning` (strict-only) | 1,241 | 128 | 22 | 106 | 2 | **17.2%** |
| Stage 4 (Final) | `warning` (strict-only) | 439 | 102 | 40 | 62 | 0 | **39.2%** |

Per-rule Stage 4 `error` breakdown:
- `cli_command`: `85.7%` (`6 TP, 1 FP, n=7`) — PASS
- `cli_flag`: `100.0%` (`9 TP, 0 FP, n=9`) — PASS
- `env_var`: `80.0%` (`8 TP, 2 FP, n=10`) — PASS
- `file_path`: `85.7%` (`6 TP, 1 FP, n=7`) — PASS
- `link`: `100.0%` (`39 TP, 0 FP, n=39`) — PASS
- `version`: `75.0%` (`3 TP, 1 FP, n=4`) — PASS (`n<10`)

The 5 remaining sampled `error` FPs are:
1. `pydantic/pydantic-ai` (`docs/harness/gh-aw.md:322`, `src/pydantic_ai_harness/gh-aw/README.md:174`): `PAI_BASE_URL` (external `gh-aw` workflow runner env var close to `PAIG_BASE_URL`).
2. `vercel/ai` (`content/docs/06-advanced/11-secure-url-fetching.mdx:178`): `node 20.19` refers to `@ai-sdk/mcp` rather than root `package.json`.
3. `vercel/ai` (`content/docs/08-migration-guides/25-migration-guide-5-0-data.mdx:585`): `pnpm drizzle-kit` invokes an external binary not in root `devDependencies`.
4. `sst/opencode` (`services/site/src/docs/content/snapshots.mdx:59`): `packages/app/notes.txt` is an illustrative file example in a rule table.

---

## 6. Stage 5 Mini Mutation Check

Five realistic stale-doc mutations were injected into isolated temporary copies across Group A (`simonw/llm`), Group B (`tj/commander.js`), and Group C (`httpie/cli`):

| ID | Group / Repo | Doc Line | Rule | Injected Drift | Result |
|---|---|---|---|---|---|
| `M1` | A / `simonw/llm` | `docs/contributing.md:37` | `cli_flag` | `--no-stream` -> `--no-streaming` | **CAUGHT** (`did you mean --no-stream?`) |
| `M2` | A / `simonw/llm` | `docs/contributing.md:63` | `file_path` | `docs/fragments.md` -> `docs/fragments_legacy.md` | **CAUGHT** (`did you mean docs/fragments.md?`) |
| `M3` | B / `tj/commander.js` | `CONTRIBUTING.md:28` | `cli_command` | `npm run check` -> `npm run check:all` | **CAUGHT** (`did you mean check:lint?`) |
| `M4` | B / `tj/commander.js` | `Readme.md:14` | `link` | `#quick-start` -> `#getting-started` | **CAUGHT** (`broken anchor #getting-started`) |
| `M5` | C / `httpie/cli` | `docs/README.md:2334` | `env_var` | `$HTTPIE_CONFIG_DIR` -> `$HTTPIE_CONFIG_PATH` | **CAUGHT** (`HTTPIE_CONFIG_PATH is not read in code`) |

**What Stage 5 caught:**
- Initially testing `http --offline-mode` in `httpie/cli/README.md:89` revealed that `httpie` intentionally uses `parse_known_args()` (`cli_allow_unknown=True`), so `cli_flag` is `UNVERIFIABLE` by design, and `manifests.py` does not parse `setup.cfg` console scripts (`http`, `https`).
- Initial `M5` on `docs/README.md:2334` (`$HTTPIE_CONFIG_DIR` -> `$HTTPIE_CONFIG_PATH`) exposed a real recall gap: `src/dockdesk/extract/markdown.py` failed to extract `` `$ENV_VAR` `` code spans prefixed with `$`. Fixing `markdown.py` (when `has_env_ctx` is true) and adding `test_dollar_prefixed_env_var_requires_env_context` lifted Stage 5 detection from `4/5` to **`5/5`** without decreasing Stage 4 precision (`93.4%` unchanged; `httpie/cli` claims `196 -> 197`).

---

## 7. Stage 6 PR Candidates (`eval/pr-candidates/`)

Nine verified `TP` findings across five external repositories (max 2 per repo; excluding `srivatsa-source/dockdesk`), checked against each repo's `CONTRIBUTING.md`, `AGENTS.md`, and `AI_POLICY.md`:

| Candidate File | Repo | Finding | Policy Status |
|---|---|---|---|
| [pydantic-ai-1.md](pr-candidates/pydantic-ai-1.md) | `pydantic/pydantic-ai` | `src/pydantic_ai_pax/AGENTS.md:368` (`tests/menu_script.py` -> `tests/pax/menu_script.py`) | **READY** (`docs/contributing.md:22-24` welcomes direct doc fixes) |
| [pydantic-ai-2.md](pr-candidates/pydantic-ai-2.md) | `pydantic/pydantic-ai` | `src/pydantic_ai_pax/AGENTS.md:485` (`tests/test_settings_compatibility.py` -> `tests/pax/test_settings_compatibility.py`) | **READY** (`docs/contributing.md:22-24`) |
| [vercel-ai-1.md](pr-candidates/vercel-ai-1.md) | `vercel/ai` | `examples/next-openai-telemetry/app/README.md:31` (`./.env.local.example` -> `../.env.local.example`) | **READY** (`CONTRIBUTING.md:15` welcomes doc/example fixes) |
| [sst-opencode-1.md](pr-candidates/sst-opencode-1.md) | `sst/opencode` | `packages/http-recorder/README.md:228` (missing `./examples` directory link) | **READY** (`CONTRIBUTING.md:10, 80, 84`; base on `dev`) |
| [sst-opencode-2.md](pr-candidates/sst-opencode-2.md) | `sst/opencode` | `services/site/src/docs/v1/content/fr/plugins.mdx:50` (`#dependencies` -> `#dépendances`) | **READY** (`CONTRIBUTING.md:10, 80, 84`; base on `dev`) |
| [Textualize-rich-1.md](pr-candidates/Textualize-rich-1.md) | `Textualize/rich` | `README.md:42` (`Python 3.8` vs `pyproject.toml:9` `>=3.10`) | **NEEDS ISSUE APPROVAL** per `AI_POLICY.md` for AI-assisted PRs |
| [Textualize-rich-2.md](pr-candidates/Textualize-rich-2.md) | `Textualize/rich` | `docs/source/introduction.rst:15` (`Python 3.8.0` vs `pyproject.toml:9` `>=3.10`) | **NEEDS ISSUE APPROVAL** per `AI_POLICY.md` for AI-assisted PRs |
| [tj-commander-1.md](pr-candidates/tj-commander-1.md) | `tj/commander.js` | `docs/help-in-depth.md:55` (`CLIFORCE_COLOR` -> `CLICOLOR_FORCE`) | **`SKIP`** (`CONTRIBUTING.md` & `AI_POLICY.md` forbid unsolicited/AI PRs) |
| [tj-commander-2.md](pr-candidates/tj-commander-2.md) | `tj/commander.js` | `Readme_zh-CN.md:30` (`#独立的可执行（子）命令` -> `#独立的可执行子命令`) | **`SKIP`** (`CONTRIBUTING.md` & `AI_POLICY.md` forbid unsolicited/AI PRs) |

---

## 8. Performance Summary

See [eval/perf.md](perf.md) for full measurements and profiling breakdown.
- **Small/medium repos (`<1,200` files):** `9/13` repos finish cold in `0.21s–10.17s` and warm in `0.19s–2.30s` at `38–70 MB` RSS.
- **Large monorepos (`6k–11k` files):** `pydantic/pydantic-ai` (`63.19s` cold / `22.11s` warm / `75.0 MB`), `vercel/ai` (`11.80s` cached-cold / `11.79s` warm / `78.9 MB`, `106.95s` completely uncached after reboot), `sst/opencode` (`27.90s` cold / `27.39s` warm / `182.0 MB`).
- **Primary bottleneck:** `FactIndex.build` accounts for `37%–68%` of warm runtime because `.dockdesk/index.sqlite` does not yet persist/reuse per-file parsed facts across runs.

---

## 9. Honest Assessment

- **What rules work well:**
  - `link` (`100.0%`, `n=39`) and `cli_flag` (`100.0%`, `n=9`) are reliable after framework-slug handling (VitePress includes/collapse, Nextra numeric routes, `mkdocs-static-i18n`, CJK punctuation normalization) and `has_dynamic_cli`/`cli_allow_unknown` guards. `link` catches real broken relative files and translated/untranslated anchor drift at scale (`28` localized anchors + `1` missing dir in `opencode`, `6` CJK anchors in `commander.js`).
  - `file_path` (`85.7%`, `n=7`) and `cli_command` (`85.7%`, `n=7`) accurately detect moved agent-instruction paths (`tests/pax/...`) and obsolete CLI subcommands (`dockdesk v3 -> v4`).
  - `version` cleanly spots `requires-python` drift (`Textualize/rich` Python 3.8 vs `>=3.10`).
- **What rules are weak or intentionally conservative:**
  - `config_key` emitted **0 errors** after Stage 4 because snippet-only YAML/JSON inference without a project config filename anchor produced 52/52 FPs in Stage 3; true config drift now relies on explicit config filename proximity or JSON schemas.
  - `--strict` undocumented warnings remain noisy (`39.2%` precision, `n=102`), especially for CLI flags documented only via prose/table text rather than `--flag` (`cli_flag` warnings `16.0%`), though `env_var` warnings (`61.5%`) catch genuinely undocumented flags/env vars.
- **Edge cases DockDesk should not claim to catch yet:**
  - CLIs using `argparse.parse_known_args()` or dynamic plugin registration (`httpie/cli`, dynamic `clai`/`pax` commands) intentionally suppress missing-flag errors to preserve precision.
  - Legacy `setup.cfg` `[options.entry_points]` console scripts (`http`, `https` in `httpie/cli`) are not yet indexed by `manifests.py`.
  - External CI/workflow runner env vars (`PAI_BASE_URL` in `gh-aw`), standalone subpackage engine requirements in monorepos (`vercel/ai` Node 20.19), external binaries run via package runners (`pnpm drizzle-kit`), and illustrative example filenames inside markdown tables (`packages/app/notes.txt`) remain outside static single-repo verification scope.
