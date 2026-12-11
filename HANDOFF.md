# DockDesk v4 — Agent Handoff

Last updated: 2026-12-11 by opencode (session 1).

This file is the source of truth for what is actually done. Update it at the end of
every work session. Never claim a result here without the command that proves it.

## Current commit / publication state

- `HEAD` = `ee08d2528bd942abaf8fdd234337f5977a0584c2` (`hardening(stage9): ...`)
  — verified with `git rev-parse HEAD`.
- Tag `rules-frozen` points at `ee08d25` — verified with `git log --oneline -5 rules-frozen`.
- `origin/main` = `927a2e906ccd57ae999985677e76a9f010f09503` (`docs: release v3.3.0 ...`).
- Local `main` is **8 commits ahead** of `origin/main` and **has not been pushed**
  — verified with `git status` and `git rev-parse origin/main`.
- Legacy tag `v3.3.0-legacy` exists.
- Branches present: `main`, `legacy-v3`, `feature/strict-refunds`,
  `test/workflow-audit-fix` (the latter two are old, unrelated).

## Verifiably done

| Item | Proof |
|---|---|
| Stages 1–9 code + eval harness | `git log --oneline`; `src/dockdesk/**`; `eval/{run.py,repos.lock.toml,heldout.lock.toml,findings.csv,precision.md,heldout_precision.md,stage9.md,REPORT.md,perf.md,pr-candidates/}` |
| Tests green | `.venv\Scripts\python.exe -m pytest -q` → `50 passed` |
| Ruff clean | `.venv\Scripts\python.exe -m ruff check .` → `All checks passed!` |
| Mypy strict clean | `.venv\Scripts\python.exe -m mypy src` → `Success: no issues found in 37 source files` |
| Stage 10 item 1 — untuned held-out round 2 run + labels | `eval/heldout2.lock.toml` (8 repos, pinned SHAs), `eval/heldout2_results/` (9 JSON files, `errors.json` = `[]`), `eval/heldout2_findings.csv` (133 rows, 37 `error`), `eval/heldout2_untuned.md` |
| Stage 10 item 2 — human review file | `eval/human_review.csv` (20 rows, `verdict` column empty) |
| `rules-frozen` tag at measurement commit | `git log --oneline -5 rules-frozen` shows `ee08d25` |
| GitHub Action / pre-commit / MCP / impact code exists | `action.yml`, `.pre-commit-hooks.yaml`, `src/dockdesk/mcp_server.py`, `src/dockdesk/impact.py` |
| Time-travel cache directory exists | `.eval-cache/timetravel/` — **but it is only a clone of this repo**, not the 5 benchmark repos. Treat item 3 as not started. |

Stage 10 untuned round 2 headline (from `eval/heldout2_untuned.md`, re-read this
session):

- Raw `error`: **13/37 = 35.1%** (Wilson 95% CI `[21.8%, 51.2%]`)
- Deduped `error`: **10/31 = 32.3%** (Wilson 95% CI `[18.6%, 49.9%]`)
- All 37 errors are labeled `TP`/`FP`; the 96 warnings are unlabeled (`verdict` blank).

## Partially done

- **Stage 10 items 1–2** are done and labeled, but **not committed** (untracked)
  and there is **no `eval/stage10.md`** yet.
- **`eval/human_review.csv`** has exactly 20 rows and 20 blank verdicts. There are
  no `confidence != high` error rows in the untuned run, so "plus every
  low-confidence finding" is vacuously satisfied. Re-check if confidence tiers
  are added.
- **Performance**: Stage 9 numbers exist in `eval/stage9.md`, but the vercel/ai
  cold regression is unexplained and cache-population cost is not fixed/re-measured
  for Stage 10.
- **README.md** is still the v3.3.0 legacy document (Ollama/dashboard/Discord/TUI).
  `dockdesk check .` correctly flags 14 stale claims in it.

## Not started (Stage 10)

- Item 3 — time-travel recall benchmark (5 partial clones, 15 rename/removal commits).
- Item 4 — change-impact (`check --since`) precision/recall on those commits.
- Item 5 — confidence tiers (90% rule on unseen data) + tier table.
- Item 6 — regression-test audit for Stage 9 held-out root causes.
- Item 7 — vercel/ai cold-regression explanation + cache-cost fix + CI timings.
- Item 8 — Datasette check.
- Post-labeling general FP fixes and tuned re-run.
- `eval/stage10.md`.

## Not started (sections 4–5)

- Phase 2 integration end-to-end audit/demo recording.
- Repo hygiene audit (`git ls-files` size listing, Phase 0 removals).
- Phase 3 deterministic `--fix`, agent-file generation, `run-blocks` opt-in.
- Phase 4 `BENCHMARK.md` + README rewrite.
- Publish branch `v4` (not pushed; do not push `main`).
- PR-candidate re-verification against current default branches.

## Orientation command results (raw, this session)

```
git status
On branch main
Your branch is ahead of 'origin/main' by 8 commits.
Untracked files:
	eval/heldout2.lock.toml
	eval/heldout2_findings.csv
	eval/heldout2_results/
	eval/heldout2_untuned.md
	eval/human_review.csv

git branch -a
  feature/strict-refunds
  legacy-v3
* main
  test/workflow-audit-fix
  remotes/origin/copilot/explain-repository-structure
  remotes/origin/feature/strict-refunds
  remotes/origin/main
  remotes/origin/test/workflow-audit-fix

git remote -v
origin	https://github.com/srivatsa-source/dockdesk.git (fetch)
origin	https://github.com/srivatsa-source/dockdesk.git (push)
```

`git log --oneline -30` top commits: `ee08d25`, `187da61`, `5abe960`, `617ded4`,
`d9a4719`, `e39e1db`, `2af60a6`, `4681eca`, `927a2e9`, ...

Tags: `rules-frozen`, `v1.0.1` … `v3.3.0`, `v3.3.0-legacy`.

## Open risks

1. **Held-out round 2 is now burned.** Any fix made after this labeling makes it a
   tuned set. A future round 3 (different repos) is required before promoting any
   rule to `error` on unseen-data evidence.
2. **Small n.** Only 37 untuned `error` findings. Per-rule CIs are very wide
   (`env_var` n=2, `file_path` n=1, `cli_command` n=3).
3. **All timings are Windows/NTFS on this machine.** Cold timings depend on OS page
   cache; do not present them as cross-platform guarantees.
4. **Self-check fails on the stale v3 README** (14 errors). This is expected until
   the Phase 4 README rewrite. New `AGENTS.md` must pass on its own.
5. `eval/` artifacts and `.eval-cache/` are large; `.eval-cache/` is gitignored,
   `eval/` is tracked (except the new untracked round-2 files).
6. The `.eval-cache/timetravel/` directory is a clone of dockdesk, not benchmark
   data. Do not mistake it for completed time-travel work.
