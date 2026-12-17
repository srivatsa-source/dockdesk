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

| repo | findings before | after (**TUNED**) | broken_anchor before | after (**TUNED**) |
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

## 2. Broken links: Sphinx/MyST targets, placeholders, and gitignored MkDocs nav

Measured causes in the 9 false positives among the 20 labeled round-3
`broken_link` findings: Sphinx extensionless `.rst` targets and MyST `(label)=`
definitions (pip), intersphinx `prefix:target` and spaced RST section
references (pip, mypy), uppercase build-time placeholder tokens such as
`ENGLISH_VERSION_URL` (fastapi), and gitignored MkDocs `nav` pages generated at
build time (uv).

Fixes, all general:

- `_resolve_doc_target` checks `.rst` alongside `.md`/`.mdx` for extensionless targets.
- `_myst_labels` caches MyST `(label)=` targets across markdown docs and marks matches `VERIFIED`.
- `_INTERSPHINX_RE` and RST space-containing section references on `.rst` docs map to `UNVERIFIABLE`.
- `_PLACEHOLDER_RE` (`ALL_CAPS_WITH_UNDERSCORE` tokens) maps to `UNVERIFIABLE`.
- `_generated_nav_target` checks `.gitignore` + `mkdocs.yml`/`mkdocs.yaml` and maps build-generated `nav` targets to `UNVERIFIABLE`.

Tests: `tests/test_stage10_link_fps.py` (`test_sphinx_extensionless_target_resolves_rst`
through `test_nav_target_that_is_not_gitignored_still_breaks`, pairing each FP fix
with a near-miss `BROKEN` test).

Before/after non-strict counts (`eval/heldout3_anchorfix_findings.csv` →
`eval/heldout3_linkfix2_findings.csv`, **TUNED / in-sample**):

| repo | findings before | after (**TUNED**) | broken_link before | after (**TUNED**) |
|---|---:|---:|---:|---:|
| fastapi/fastapi | 50 | 37 | 38 | 25 |
| go-task/task | 74 | 74 | 0 | 0 |
| vitejs/vite | 12 | 12 | 0 | 0 |
| psf/black | 38 | 38 | 36 | 36 |
| pypa/pip | 11 | 5 | 6 | 0 |
| python/mypy | 9 | 8 | 4 | 3 |
| astral-sh/uv | 129 | 81 | 49 | 1 |
| pytest-dev/pytest | 1 | 1 | 0 | 0 |
| **total** | **324** | **256** | **133** | **65** |

On the 20 labeled `broken_link` sample rows (**in-sample / TUNED**), all **11/11**
`TP`s remain reported and **8/9** `FP`s are eliminated (`11/12 = 91.7%` in-sample;
`1` `uv` gitignored target with `#uv_system_certs` anchor on a `.md` fragment pattern remained).

## 3. Remaining 65 Round-3 `broken_link` findings: MyST slash labels and `en/` i18n fallback (TUNED)

Labeled **100% (`65/65`)** of the remaining Round-3 `link` findings in
`eval/heldout3_link_65_labeled.csv`:
- **2 TP** (`fastapi/fastapi README.md:144` `tutorial/#install-fastapi`, `astral-sh/uv crates/README.md:91` `./uv-python`)
- **63 FP**: `36` `myst_label_with_slash` (`psf/black` `(labels/...)=`), `24` `i18n_dir_locale_fallback` (`fastapi/fastapi` `docs/<lang>/docs/...` referencing English fallback pages `docs/en/docs/...`), and `3` `vendored_external_doc` (`python/mypy` `mypyc/external/googletest/README.md`, marked `low` confidence and appended to `eval/human_review.csv`).

Fixes, both general:

- Allowed `/` in `_MYST_LABEL_DEF_RE` (`^\(([A-Za-z0-9_./:+-]+)\)=\s*$`) and enabled `_myst_labels` lookup for extensionless label refs (`not Path(path_part).suffix`).
- Added `_i18n_locale_fallback` in `src/dockdesk/verify/rules/link.py` so directory-localized docs (`<prefix>/<locale>/...` where a sibling `<prefix>/en/` dir exists) resolve against `<prefix>/en/...` when the English target genuinely exists.

Tests: `tests/test_stage10_link_fps.py` (`test_myst_slash_label_and_missing_slash_label_near_miss`, `test_i18n_locale_dir_fallback_and_broken_translation_near_miss`).

Before/after non-strict counts (`eval/heldout3_linkfix2_findings.csv` → `eval/heldout3_linkfix3_findings.csv`, **TUNED / in-sample**):

| repo | findings before | after (**TUNED**) | broken_link before | after (**TUNED**) |
|---|---:|---:|---:|---:|
| psf/black | 38 | 2 | 36 | 0 |
| fastapi/fastapi | 37 | 13 | 25 | 1 |
| python/mypy | 8 | 8 | 3 | 3 |
| astral-sh/uv | 81 | 81 | 1 | 1 |
| pypa/pip | 5 | 5 | 0 | 0 |
| go-task/task | 74 | 74 | 0 | 0 |
| vitejs/vite | 12 | 12 | 0 | 0 |
| pytest-dev/pytest | 1 | 1 | 0 | 0 |
| **total** | **256** | **196** | **65** | **5** |

Remaining `5` `link` findings (`TUNED / in-sample`): `2` TP + `3` low-confidence `vendored_external_doc` (`python/mypy mypyc/external/googletest/README.md`).

