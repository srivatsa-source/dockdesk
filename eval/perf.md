# DockDesk v4 Performance Evaluation

Measured across all 13 pinned repositories on Windows 11 (`eval/run.py`, `TIMEOUT_SECONDS = 120`) using isolated subprocesses (`dockdesk check -C <repo> --no-baseline --format json --fail-on never`). Cold runs clear `.dockdesk/` before execution; warm runs immediately follow; peak RSS (`PeakWorkingSetSize`) is recorded via Win32 `K32GetProcessMemoryInfo`.

## Per-Repo Timing & Memory (Final Run, Post-Stage 5)

| Group | Repo | Files (Docs) | Claims | Cold (s) | Warm (s) | Peak MB |
|---|---|---:|---:|---:|---:|---:|
| A | `pydantic/pydantic-ai` | 6,066 (540) | 9,363 | 63.19 | 22.11 | 75.0 |
| A | `openai/openai-agents-python` | 1,557 (446) | 1,786 | 19.52 | 6.08 | 66.9 |
| A | `modelcontextprotocol/python-sdk` | 1,052 (113) | 1,449 | 10.17 | 2.30 | 46.2 |
| A | `simonw/llm` | 116 (30) | 811 | 0.96 | 0.71 | 44.4 |
| A | `mitmproxy/mitmproxy` | 927 (78) | 96 | 1.45 | 1.22 | 69.9 |
| B | `modelcontextprotocol/typescript-sdk` | 1,200 (107) | 644 | 2.15 | 1.69 | 45.7 |
| B | `vercel/ai` | 9,380 (438) | 755 | 11.80 | 11.79 | 78.9 |
| B | `sst/opencode` | 10,784 (747) | 27,616 | 27.90 | 27.39 | 182.0 |
| B | `tj/commander.js` | 193 (12) | 233 | 0.49 | 0.49 | 41.5 |
| C | `httpie/cli` | 202 (17) | 197 | 0.45 | 0.48 | 39.2 |
| C | `pre-commit/pre-commit` | 176 (2) | 4 | 0.25 | 0.25 | 38.2 |
| C | `Textualize/rich` | 494 (86) | 11 | 0.68 | 0.68 | 40.7 |
| D | `srivatsa-source/dockdesk` | 50 (1) | 94 | 0.21 | 0.19 | 38.3 |

*Note on OS-level cold NTFS I/O variance:* Immediately after a cold host restart (completely uncached filesystem metadata/blocks), `vercel/ai` (9,380 files) took `106.95s` cold vs `14.40s` warm, and `sst/opencode` (10,784 files) exceeded the 120s subprocess timeout once during cold NTFS reads (`eval/results/errors.json` was `0` once NTFS metadata was warm, completing in `27.90s` cold / `27.39s` warm). Zero crashes occurred across all runs.

## Phase Breakdown on the Three Largest Repos

Measured directly via `Discovery`, `FactIndex.build`, `extract_claims_from_file`, `verify_claims`, and `LinkStore.save_run` (with warm OS page cache):

| Repo | `Discovery` | `FactIndex.build` | `extract` | `verify` | `LinkStore.save_run` | Total |
|---|---:|---:|---:|---:|---:|---:|
| `pydantic/pydantic-ai` | 0.60s | **8.58s** (36.7%) | 4.80s | 7.40s | 2.02s | 23.40s |
| `vercel/ai` | 0.73s | **8.62s** (68.2%) | 2.11s | 1.03s | 0.14s | 12.64s |
| `sst/opencode` | 1.30s | **12.94s** (49.3%) | 5.38s | 5.82s | 0.81s | 26.24s |

## Bottleneck Analysis (Cold vs Warm)

1. **Why `FactIndex.build` dominates both cold and warm runs:**
   Inspection of `src/dockdesk/facts/index.py` (`FactIndex.build`, lines 110–150) shows that DockDesk currently does **not** read cached file facts from `.dockdesk/index.sqlite`. Every `dockdesk check` invocation re-reads and tree-sitter parses all discovered Python/JS/TS source files (`8.6s` on `vercel/ai`, `12.9s` on `sst/opencode`), and runs `git log` for rename detection (`_load_git_renames`).
2. **Why `LinkStore` does not accelerate warm runs:**
   `src/dockdesk/store.py` (`LinkStore.save_run`) writes extracted `claims`, `claim_links`, and `file_hashes` into `.dockdesk/index.sqlite` purely to power `dockdesk impact` and MCP queries; it is write-only during `dockdesk check`. As a result, once the OS page cache is warm, cold and warm timings converge (`27.90s` vs `27.39s` on `sst/opencode`; `11.80s` vs `11.79s` on `vercel/ai`). The `2–7x` speedup seen between first cold and warm runs on `pydantic/pydantic-ai` (`63.19s -> 22.11s`) and `openai/openai-agents-python` (`19.52s -> 6.08s`) comes from OS filesystem caching rather than application-level caching.
3. **Why `pydantic/pydantic-ai` `verify` takes 7.40s:**
   `9,363` claims (heavy `file_path` and `link` resolution across 540 docs and 6,066 files) plus `difflib.get_close_matches` / heading extraction across large doc sets.
4. **Memory footprint (`PeakWorkingSetSize`):**
   12 of 13 repos stay within **38–79 MB** RSS. Only `sst/opencode` (`27,616` claims across 747 multilingual MDX docs) reaches **182.0 MB** due to holding all `Claim` and `Finding` outcome objects and heading caches in memory simultaneously.

## Optimization Targets for Later

1. **Incremental fact caching in `.dockdesk/index.sqlite`:** Store per-file serialized `Fact` lists keyed by `(rel_path, mtime_ns, size)` or `content_hash` in SQLite so warm runs skip tree-sitter parsing for unchanged files (expected to cut warm `FactIndex.build` on 10k-file monorepos from ~9–13s down to `<1s`, meeting the `<1s` warm target even on large monorepos).
2. **Batch `LinkStore.save_run` SQL writes:** Replace per-row `self._conn.execute(...)` loops in `src/dockdesk/store.py` with `executemany(...)` and bulk `DELETE` by `doc_path IN (...)` (cutting SQLite write time on 10k–27k claims).
3. **Skip heavy AST parsing on excluded/generated/test directories early in `FactIndex.build`:** Currently `is_non_product_path` skips CLI/config emission inside `python_facts.py` / `js_facts.py` *after* reading and tree-sitter parsing the file; filtering non-env AST work or skipping known bundle outputs earlier avoids reading/parsing thousands of test files on monorepos like `vercel/ai`.
4. **Optional multiprocessing for `FactIndex.build` on repos >1,000 code files:** Parallel tree-sitter parsing across worker processes when no incremental cache exists would reduce cold time on `sst/opencode` and `vercel/ai` by ~3–4x on multi-core runners.
