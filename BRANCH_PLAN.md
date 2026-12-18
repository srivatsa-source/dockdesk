# Branch plan: v4 to main

Status: prepared only. No merge, no force push, and no change to `main` has been made.

## Remote state

Verified with `git ls-remote`:

```
927a2e906ccd57ae999985677e76a9f010f09503	refs/heads/main
69bad05fd81c973c286345d015b3666ec8979e2d	refs/heads/v4
927a2e906ccd57ae999985677e76a9f010f09503	refs/tags/v3.3.0-legacy
```

The tag `v3.3.0-legacy` exists on the remote at `927a2e9` and was pushed during this wrap-up. The local branch `legacy-v3` stays at `927a2e9`. A remote branch named `legacy-v3` does not exist; only the local branch and the remote tag preserve v3.

## What main would lose

Measured against `origin/main` (`927a2e9`) and `v4` (`69bad05`). `main` contains `132` files, `6,598,611` bytes, that are not present in `v4`.

| Group | Files | Bytes |
|---|---:|---:|
| Root v3 files | 23 | 5,815,443 |
| `dockdesk/` v3 package | 32 | 409,453 |
| `dashboard/` React app | 27 | 283,872 |
| `tests/` v3 tests | 47 | 83,558 |
| `.github/` v3 workflows | 3 | 6,285 |
| **Total** | **132** | **6,598,611** |

Largest v3 files that would leave `main`:

| Bytes | Path |
|---:|---|
| 4,924,652 | `demo.gif` |
| 453,814 | `history.diff` |
| 195,657 | `audit_history.jsonl` |
| 116,907 | `dashboard/package-lock.json` |
| 104,380 | `old_cli.py` |
| 80,344 | `dockdesk/cli.py` |
| 67,694 | `dockdesk/nodes.py` |
| 50,951 | `extracted.py` |
| 35,619 | `dockdesk/changelog.py` |
| 27,689 | `dashboard/src/components/SettingsPanel.jsx` |

This includes the v3 CLI, TUI, dashboard, Discord integration, model management, legacy tests, and root files. The v3 tree remains recoverable from tag `v3.3.0-legacy` and local branch `legacy-v3`.

For comparison, `v4` contains `214` files, `6,561,239` bytes, not present in `main` at `69bad05`: `eval/` `157` files and `6,115,146` bytes, `src/` `41` files and `328,403` bytes, `tests/` `12` files and `102,107` bytes, root files `3` files and `14,190` bytes, and `.github/` `1` file and `1,393` bytes.

## Repo junk still present in v4 by size

Tracked files in `v4` at `69bad05` total `6,590,004` bytes. `eval/` is `157` files and `6,115,146` bytes (`5.83 MiB`), out of `6.28 MiB` of tracked content.

Largest tracked files in `v4`:

| Bytes | Path |
|---:|---|
| 1,116,631 | `eval/human_review.csv` |
| 512,964 | `eval/heldout3_untuned_results/fastapi__fastapi.json` |
| 310,527 | `eval/heldout3_findings.csv` |
| 178,378 | `eval/postgate_tt_head_candidates.json` |
| 176,147 | `eval/findings.csv` |
| 174,178 | `eval/postgate_autopsy_topology.json` |
| 167,362 | `eval/postgate_tt_fresh_cases_d_excluded.json` |
| 149,919 | `eval/heldout_results/google-gemini__gemini-cli.json` |
| 149,327 | `eval/postgate_since_fresh_commits.json` |
| 136,464 | `eval/results/sst__opencode.json` |

Ignored local artifacts are much larger than tracked content:

| Directory | MiB | Tracked |
|---|---:|---|
| `.eval-cache/` | 4949.52 | no |
| `.venv/` | 160.81 | no |
| `.git/` | 17.64 | not tracked |
| `.mypy_cache/` | 15.45 | no |
| `eval/` | 6.05 | yes |
| `.dockdesk/` | 0.12 | no |

The ignored directories are local only and are not part of the v4 tree. `eval/` is tracked bloat and should be a separate cleanup decision.

## Proposed sequence (not executed)

1. Keep `v3.3.0-legacy` on the remote as the v3 archive. If a remote branch is also required, push local `legacy-v3` before touching `main`; it is currently local only.
2. Choose the main transition method with maintainer approval:
   - Replace `main` with the v4 tree after preserving v3 with the tag and branch. This is the path that makes `main` lose the v3 files listed above.
   - Or merge `v4` into `main` with an explicit deletion of the v3 tree in the merge result. A plain merge alone would retain v3 files that v4 does not delete.
3. Decide whether tracked `eval/` output belongs on `main`. The frozen tag already preserves the measured ruleset and artifacts, so heavy raw results can be moved out later if repository size matters.
4. Re-run the four local checks on the final v4 commit (`pytest`, `ruff`, `mypy`, `dockdesk check . --fail-on never`) before any push to `main`.
5. Open a PR or get explicit approval for the `main` update. Do not force push `main` without approval. Do not merge from this session.
