# DockDesk v4 — Stage 10 Gate Report (Parts A–C)

Date: 2026-12-17
Evaluated commit (rules): `97a9231` (strictly untuned after Part B; no rule changes during Part C)

---

## Part A: Housekeeping Summary

- **Pushed to `origin/v4`**: `ba30d04..5fbbc6c HEAD -> refs/heads/v4` (Part C commits push to `v4` at completion).
- **Round 3 relabeled `TUNED` (in-sample)**: Updated `eval/stage10.md`, `eval/stage10_fixes.md`, and `HANDOFF.md` so all Round-3 post-fix numbers (`11/12` link and `2/5` link) are explicitly marked `TUNED (in-sample)`.
- **Self-check clean (`0` findings)**: Fixed `agent_file` staleness rule (`src/dockdesk/verify/rules/agent_file.py` skips `_DOC_EVIDENCE_EXTS`) and updated stale v3 references in `README.md` and `AGENTS.md`. `.venv\Scripts\dockdesk.exe check . --fail-on never` returns `0 error(s), 0 warning(s) across 2 doc file(s)`.
- **`verify/` coverage >= 90%**: `verify/` coverage raised to `90.4%` (`972/1075` statements; `extract/` `91.2%`, `facts/` `90.7%`, `91%` overall across `86` tests).

---

## Part B: Remaining 65 Round-3 Link Findings (`TUNED`)

- **Labeled 65/65 findings** in `eval/heldout3_link_65_labeled.csv`: `2 TP`, `63 FP`, `0 UNCLEAR`.
  - `myst_label_with_slash`: `36 FP` (`psf/black`)
  - `i18n_dir_locale_fallback`: `24 FP` (`fastapi/fastapi`, verified via `scripts/docs.py:42-52,223-246`)
  - `vendored_external_doc`: `3 FP` (`python/mypy` `mypyc/external/googletest/README.md`, marked `confidence=low` and appended to `eval/human_review.csv`, now `23` blank-verdict rows total)
- **Fix 3 (`97a9231`, general + near-miss/TP tests)**:
  - Allowed `/` inside extensionless Sphinx/MyST explicit label definitions/targets (`src/dockdesk/verify/rules/link.py`).
  - Added general sibling-English fallback `<prefix>/<locale>/...` -> `<prefix>/en/...` when both directories exist (`src/dockdesk/verify/rules/link.py`).
- **Tuned Round-3 delta** (`eval/heldout3_linkfix3_findings.csv`):
  - Non-strict warnings: `256 -> 196` (`TUNED`)
  - `link` warnings: `65 -> 5` (`2 TP`, `3` vendored `googletest` FPs; `psf/black` `36 -> 0`, `fastapi/fastapi` `25 -> 1`; **`2/5 = 40.0% TUNED`**)

---

## Part C — Step 6: Time-Travel Recall Benchmark (`--since` Mode)

- **Script / Output**: `eval/stage10_tt_since_bench.py`, `eval/stage10_tt_since_results.json`
- **Method**: `15` verified stale cases (`TT01`–`TT15`) across `6` pinned `--filter=blob:none` partial clones (`httpie/cli`, `pallets/click`, `psf/black`, `openai/openai-agents-python`, `pydantic/pydantic-ai`, `vercel/ai`). Every case pairs a removal/rename commit `rem` (`rem` is an ancestor of `fix^`) with a downstream doc-fix commit `fix`. DockDesk checks out `fix^` in a detached worktree (`GIT_NO_LAZY_FETCH=1`, clean `.dockdesk/`) and runs `check --since <rem>^` and full-repo `check`.
- **Recall**:
  - **`--since` mode**: **`5 / 15` (`33.3%`, Wilson 95% CI `15.2%–58.3%`)**
  - **Full-repo mode**: **`7 / 15` (`46.7%`, Wilson 95% CI `24.8%–69.9%`)**

| ID | Repo | Kind | `fix` -> `rem` | Doc path | `--since` | Full | Impacted? | Miss root cause (for every `--since` miss) |
|---|---|---|---|---|---|---|---|---|
| `TT01` | `httpie/cli` | `cli_command` | `fe8b547c` <- `2ffd8d9d9b` | `CONTRIBUTING.rst` | **YES** | YES | Y | — |
| `TT02` | `httpie/cli` | `cli_flag` | `a15fd6f9` <- `4f1c9441` | `docs/README.md` | no | no | Y | `setup.py` multiline `entry_points` + wrapper CLI parser not extracted (`cli_names=empty` -> `--response-as` skipped) |
| `TT03` | `httpie/cli` | `cli_flag` | `c7657e3c` <- `923a8b71` | `README.rst` | no | no | n | `--traceback` appears inside indented literal usage synopsis block (not extracted) |
| `TT04` | `httpie/cli` | `link`/`file_path` | `dd2c9513` <- `a5288f0c` | `docs/packaging/README.md` | no | no | n | Claim is an external `https://github.com/.../release.yml` badge/URL (external URLs skipped by design) |
| `TT05` | `pallets/click` | `file_path` | `3ee9309b` <- `97b300c4` | `docs/contributing.md` | **YES** | YES | Y | — |
| `TT06` | `pallets/click` | `file_path` | `32ac271a` <- `97b300c4` | `docs/contributing.md` | **YES** | YES | Y | — |
| `TT07` | `psf/black` | `file_path` | `74371e20` <- `a57ab326` | `docs/usage_and_configuration/the_basics.md` | no | no | n | `src/black_primer/cli.py` is inside sample CLI error output (`error: cannot format src/black_primer/cli.py: ...`), suppressed as sample output |
| `TT08` | `psf/black` | `file_path` | `c7fc2438` <- `a57ab326` | `docs/usage_and_configuration/the_basics.md` | no | no | n | Same as `TT07` (suppressed as sample error output line) |
| `TT09` | `psf/black` | `version` | `e974fc3c` <- `b4dca26c` | `README.md` | **YES** | YES | Y | — |
| `TT10` | `openai/openai-agents-python` | `link`/`file_path` | `64cd5dfc` <- `12ce34d8` | `docs/sandbox/clients.md` | no | no | n | Claim is an external GitHub URL (`.../runloop/...`) + Python symbol `RunloopSandboxClient` (Phase 3 symbol rule) |
| `TT11` | `pydantic/pydantic-ai` | `file_path` (`AGENTS.md`) | `829a1dab` <- `ef13bc118` | `src/pydantic_ai_harness/AGENTS.md` | no | no | n | Relative path `agent_docs/index.md` still resolves against `doc_path.parent` (`src/pydantic_ai_harness/`), whereas monorepo move meant repo-root-relative path (`src/pydantic_ai_harness/agent_docs/index.md`) |
| `TT12` | `vercel/ai` | `link` (API ref) | `d0e75d137` <- `c65f654be` | `docs/pages/docs/api-reference.mdx` | no | **YES** | **n** | **`impact.py:122-126` gap**: raw `"./api-reference/create-ai"` is matched as string literal against `changed_set` (`"docs/pages/docs/api-reference/create-ai.mdx"`); full-repo catches it, `--since` drops it |
| `TT13` | `vercel/ai` | `link` (API ref) | `391124ef4` <- `c65f654be` | `docs/pages/docs/api-reference.mdx` | **YES** | YES | Y | Caught only because `d0e75d137` modified `doc_path` in the `[rem^..fix^]` window (`doc modified` reason in `impact.py:111`) |
| `TT14` | `vercel/ai` | `link` (API ref) | `bb80c3d82` <- `c65f654be` | `docs/pages/docs/api-reference/ai-stream.mdx` | no | **YES** | **n** | Same **`impact.py:122-126` gap** as `TT12`: relative `"./openai-stream"` does not match `"docs/pages/docs/api-reference/openai-stream.mdx"` in `changed_set` |
| `TT15` | `vercel/ai` | `link` (guide) | `61ec9f49a` <- `df3f90694` | `docs/pages/docs/getting-started.mdx` | no | no | n | Full `https://sdk.vercel.ai/docs/guides/openai#guide-chat-bot` external URL (external URLs skipped by design) |

### Replaced cases (why this set differs from the first 13-case bench)

The first bench (`eval/time_travel_cases.toml`, 13 cases) was replaced because 7 of
its 13 cases were doc-only typo/copy fixes with **no removal or rename commit**: at
`fix^` the referenced flag/path never existed in the code tree, so there is no
change for `--since` to key off. A `--since` benchmark needs a real `rem` ancestor
of `fix^`. The 15-case bench therefore requires every case to have a locatable
removal/rename commit, and it deliberately keeps three external-URL cases that are
known misses by design (external URLs are skipped), so the set is not filtered to
wins.

Dropped from the original 13:

| Original case | Token | Why dropped |
|---|---|---|
| `tt-httpie@3ad408add7` | `extras/benchmarks/run.py` | No `--diff-filter=DR` removal commit; token appears only in a `$ python ...` fenced command that extraction skips, so it cannot exercise `--since`. |
| `tt-httpie@6774998012` | `--request` | Doc-only copy fix; flag exists in code at `fix^`; no code/fact removal. |
| `tt-httpie@5ff43b659f` | `--request` | Same as above. |
| `tt-httpie@7ccdece39f` | `--https` | Doc-only typo; no removal commit. |
| `tt-commander@d355b52d20` | `CLIFORCE_COLOR` | Doc-only typo; the env var never existed; no code change. |
| `tt-commander@f2eb7e30a5` | `--harmoney` | Doc-only misspelling; no removal commit. |
| `tt-commander@a094ef2c61` | `storeOptionsAsProperties.action.js` | Prose reference, not a repository path; no removal. |

Rejected during replacement mining (candidate files under `.eval-cache/`):

| Candidate | Why rejected |
|---|---|
| `simonw/llm` (repo) | Docs too sparse: only 4 doc-fix candidates and none has a locatable removal (`.eval-cache/stale2-llm.txt` is 434 bytes). |
| `pre-commit/pre-commit` (repo) | Zero candidate commits (`.eval-cache/tt-precommit-candidates.json` = `[]`). |
| `simonw/datasette` (repo) | Candidates are `m2m-prototype-notes.md` scratch notes and `views/*.py` / `utils/__init__.py` module references (package-relative, not repository paths), plus SQLite-version prose. No verifiable doc-claim + removal pair. |
| `commander/esm.mjs` | Package import specifier, not a repository path. |
| httpie `--depth`, `--printf`, `--rm`, `XBPS_*`, `SOURCE_DATE_EPOCH` | Third-party packaging-tool flags/env vars, not HTTPie's own CLI/env. |
| black `--no-cov`, `--parallel` | tox/pytest flags, not Black's CLI. |
| black `src/black_primer/cli.py` (sample error line) | Appears inside `error: cannot format ...` sample output, suppressed as example text. |
| commander `--vegan`, `--save-dev`, `./index.test.js` | Docs-only example flag, npm flag, and test-runner output; not Commander's CLI/path. |
| datasette `views/*.py`, `utils/__init__.py` | Module references, not repository file claims. |

---

## Part C — Step 7: `--since` Precision on 68 Untuned Ordinary Commits

- **Scripts / Data**: `eval/stage10_since_commits_all.json`, `eval/stage10_since_precision_run.py`, `eval/stage10_since_precision_summary.json`, `eval/stage10_since_precision.csv`
- **Sample**: `68` non-merge commits with no subsequent stale-doc fix across `8` pinned partial clones (`httpie/cli` `11`, `pallets/click` `11`, `psf/black` `8`, `tj/commander.js` `4`, `simonw/llm` `4`, `openai/openai-agents-python` `11`, `pydantic/pydantic-ai` `11`, `vercel/ai` `8`).
- **Two pools**:
  - **Original 42** (`eval/stage10_since_commits.json`): 7 commits each from `httpie/cli`, `pallets/click`, `psf/black`, `openai/openai-agents-python`, `pydantic/pydantic-ai`, `vercel/ai`. Chosen as ordinary code/test commits with no doc-fix follow-up.
  - **Added 26** (`eval/stage10_since_commits_all.json` minus the original 42): 4 each from `httpie/cli`, `pallets/click`, `openai/openai-agents-python`, `pydantic/pydantic-ai`, plus 4 `tj/commander.js`, 4 `simonw/llm`, 1 `psf/black`, 1 `vercel/ai`. Selected **before running** by changed paths only: `pyproject.toml`, `setup.cfg`, `package.json`, `Makefile`, CLI parser modules, and `.github/workflows/*.yml`. The two new repos (`commander.js`, `llm`) were added because they have dense CLI/env docs; the other 22 add manifest/CLI/CI-touching commits to the same six repos.
- **Pool results**:
  - Original 42: **`42 / 42` commits with `0` findings**; `0` findings total, so precision is **undefined (`n = 0`)**.
  - Added 26: **`22 / 26` commits with `0` findings (`84.6%`)**; **`4 / 26`** commits emit **`8`** findings.
  - Combined: **`64 / 68` commits with `0` findings (`94.1%`)**.
  - Added-26 raw `--since` precision: **`1 / 8` (`12.5%`, Wilson 95% CI `2.2%–47.1%`)**.
  - Added-26 deduped precision (by `repo, doc_path, line, normalized`): **`1 / 5` (`20.0%`, Wilson 95% CI `3.6%–62.4%`)**.
  - Combined raw/deduped precision is identical to added-26 (`1/8`, `1/5`) because the original 42 emitted no findings.

### Findings & Verdicts (Untuned `97a9231`)

1. `psf/black@9a1f64e920a3` (`docs/usage_and_configuration/the_basics.md:93`, `version`) — **FP** (`high`): `"only if the target versions are all Python 3.5 or higher:"` vs `pyproject.toml:37` `requires-python = ">=3.10"`. Explains Black's syntax `--target-version=py35` support, not runtime requirement; triggered via `MANIFEST_IMPACT_KINDS["pyproject.toml"]` when pytest options changed.
2. `vercel/ai@eec6f494170d` (`apps/docs/AGENTS.md:36`, `cli_command`) — **FP** (`high`): `"agent file claim pnpm sync-content may be stale"` vs `apps/docs/package.json:7` (`"sync-content": "node scripts/sync-content.mjs"`). Script is valid and commit touched `packages/*/package.json`, not `apps/docs/package.json`.
3. `vercel/ai@eec6f494170d` (`apps/docs/AGENTS.md:47`, `cli_command`) — **FP** (`high`): `"agent file claim pnpm validate:site may be stale"` vs `apps/docs/package.json:13` (`"validate:site": "pnpm test:site && pnpm build:site"`). Same root cause as #2.
4. `vercel/ai@eec6f494170d` (`content/docs/08-migration-guides/25-migration-guide-5-0-data.mdx:585`, `cli_command`) — **FP** (`high`): `"pnpm drizzle-kit generate"` flagged against `tools/analyze-downloads/package.json:8`. Third-party CLI command in migration guide, surfaced by `package.json` blast-radius.
5–7. `vercel/ai@65f3977c8dd9` — exact same 3 FPs as #2–#4 triggered when root `package.json` (`turbo test`) changed.
8. `tj/commander.js@1536d5bb9da3` (`docs/help-in-depth.md:55`, `env_var`) — **TP** (`high`): Doc reads `"respecting environment variables for NO_COLOR, FORCE_COLOR, and CLIFORCE_COLOR"`; `lib/command.js:2800` actually reads `process.env.CLICOLOR_FORCE !== undefined`. Triggered because commit modified `lib/command.js`.

### Per-Rule TP / FP / UNCLEAR (`--since`, Untuned `97a9231`)

Raw findings (no dedupe):

| Rule (`kind`) | Pool | TP | FP | UNCLEAR | n | Precision | Wilson 95% CI |
|---|---|---:|---:|---:|---:|---:|---|
| `cli_command` | original 42 | 0 | 0 | 0 | 0 | — | — |
| `env_var` | original 42 | 0 | 0 | 0 | 0 | — | — |
| `version` | original 42 | 0 | 0 | 0 | 0 | — | — |
| `cli_flag`, `file_path`, `link`, `config_key` | original 42 | 0 | 0 | 0 | 0 | — | — |
| `cli_command` | added 26 | 0 | 6 | 0 | 6 | 0.0% | `0.0%–39.0%` |
| `env_var` | added 26 | 1 | 0 | 0 | 1 | 100.0% | `20.7%–100.0%` |
| `version` | added 26 | 0 | 1 | 0 | 1 | 0.0% | `0.0%–79.3%` |
| `cli_flag`, `file_path`, `link`, `config_key` | added 26 | 0 | 0 | 0 | 0 | — | — |
| all rules | combined 68 | 1 | 7 | 0 | 8 | 12.5% | `2.2%–47.1%` |

Deduped by `repo, doc_path, line, normalized`:

| Rule (`kind`) | Pool | TP | FP | UNCLEAR | n | Precision | Wilson 95% CI |
|---|---|---:|---:|---:|---:|---:|---|
| `cli_command` | original 42 | 0 | 0 | 0 | 0 | — | — |
| `env_var` | original 42 | 0 | 0 | 0 | 0 | — | — |
| `version` | original 42 | 0 | 0 | 0 | 0 | — | — |
| `cli_command` | added 26 | 0 | 3 | 0 | 3 | 0.0% | `0.0%–56.2%` |
| `env_var` | added 26 | 1 | 0 | 0 | 1 | 100.0% | `20.7%–100.0%` |
| `version` | added 26 | 0 | 1 | 0 | 1 | 0.0% | `0.0%–79.3%` |
| all rules | combined 68 | 1 | 4 | 0 | 5 | 20.0% | `3.6%–62.4%` |

`UNCLEAR` is `0` for every rule in both pools. The `cli_command` FPs are three
agent-file claims duplicated across two `vercel/ai` commits (`pnpm sync-content`,
`pnpm validate:site`, `pnpm drizzle-kit`) plus one migration-guide external CLI.
The `version` FP is the Black `--target-version` support prose. The `env_var` TP is
the Commander `CLIFORCE_COLOR` doc typo.

### Tuning status

- Rules evaluated: `97a9231` (last rule change was Part B, commit `97a9231` itself).
  No rule changes were made during Part C, so all 68 commits are **untuned** for the
  measured rules.
- The 68 commits were **not** used to tune rules. The original 42 were run first;
  the 26 additions were selected by changed paths (manifests / CLI parsers / CI
  workflows) **before** the second run, not by their findings.
- Tuned inputs remain the Stage 10 Round 2 and Round 3 samples (Round 3 is explicitly
  `TUNED`), plus the 65 labeled Round-3 link findings used for Part B. Those are
  **not** held-out data.
- The 15 time-travel cases were run after the last rule change and produced no rule
  edits; they are measurement-only, not held-out precision evidence.

### `--since` Error-Promotion Eligibility (`>= 90%` and `n >= 15` on untuned commits)

| Rule (`kind`) | Raw TP / n | Raw precision | Wilson 95% CI | Dedup TP / n | Dedup precision | Promoted to `error`? |
|---|---|---:|---|---:|---:|---|
| `cli_command` | `0 / 6` | `0.0%` | `0.0%–39.0%` | `0 / 3` | `0.0%` | **No** (`n < 15`, `< 90%`) |
| `env_var` | `1 / 1` | `100.0%` | `20.7%–100.0%` | `1 / 1` | `100.0%` | **No** (`n < 15`) |
| `version` | `0 / 1` | `0.0%` | `0.0%–79.3%` | `0 / 1` | `0.0%` | **No** (`n < 15`, `< 90%`) |
| `cli_flag`, `file_path`, `link`, `config_key` | `0 / 0` | — | — | `0 / 0` | — | **No** (`n = 0 < 15`) |

**Gate conclusion**: **the bar was not met for any rule.** No rule has both `>= 90%`
precision and `n >= 15` on untuned `--since` commits (`env_var` is `1/1`; `cli_command`
is `0/6`; `version` is `0/1`; the rest are `n = 0`). All rules remain `warning`.
In Part D (Step 8), `--since` must stop blindly re-evaluating entire `CLI_COMMAND` /
`VERSION` claim sets across monorepos via `MANIFEST_IMPACT_KINDS`, resolve relative
link/path diffs directly in `git diff`, and become diff-driven without building a
full `FactIndex`.
