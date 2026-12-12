# Stage 10 general FP fixes (measured on round 3)

Round 3 (`eval/heldout3.lock.toml`, 8 repos) is **tuning data**: every fix here was
derived from its labeled sample (`eval/heldout3_sample.csv`). Precision numbers are
recorded to show direction, not as held-out evidence. Any future promotion to
`error` needs a fresh round 4.

Before/after counts come from full runs of the same lock:
`eval/heldout3_untuned_results/` → `eval/heldout3_anchorfix_results/`
(`eval/heldout3_anchorfix_findings.csv`).

## 1. Broken anchors: VitePress slugs and spaced custom ids

Measured causes in the 20 labeled round-3 `broken_anchor` findings: 13 VitePress
slugs (`.`/`_` collapse to `-`) and 7 explicit heading ids written `{ #id }`.

Fixes, both general:

- `CUSTOM_HEADING_ID_RE` accepts spaces inside `{ #id }`, and the id is stripped
  before slugging.
- `extract_heading_slugs(..., vitepress=True)` also emits VitePress slugs
  (`@mdit-vue/shared` rules: punctuation/whitespace runs → `-`, trim dashes,
  leading digit prefixed `_`) when the doc lives under a `.vitepress/` project.
  GitHub slugs are still emitted, so either anchor form resolves.
- Project detection walks the doc's ancestors for `.vitepress/`, so docs under
  `website/src/...` resolve to `website/.vitepress` (go-task) as well as
  `docs/.vitepress` (vite).

Tests: `tests/test_stage10_link_fps.py` (VitePress hit, ancestor VitePress,
non-VitePress near-miss still broken, spaced id hit, spaced-id typo still broken)
and `tests/test_extract_markdown.py` (spaced ids).

| repo | findings before | after | broken_anchor before | after |
|---|---:|---:|---:|---:|
| fastapi/fastapi | 631 | 50 | 581 | 0 |
| go-task/task | 166 | 74 | 92 | 0 |
| vitejs/vite | 43 | 12 | 31 | 0 |
| psf/black | 38 | 38 | 0 | 0 |
| pypa/pip | 11 | 11 | 0 | 0 |
| python/mypy | 9 | 9 | 0 | 0 |
| astral-sh/uv | 129 | 129 | 0 | 0 |
| pytest-dev/pytest | 1 | 1 | 0 | 0 |
| **total** | **1028** | **324** | **704** | **0** |

All 20 labeled anchors were false positives; no condition other than
`broken_anchor` changed count. The full 704 removed findings are consistent with
those two causes; the sample's 20/20 is the measured evidence, not a claim about
all 704.
