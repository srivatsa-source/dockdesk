# PR Candidate: `Textualize/rich` #1 — Outdated Python 3.8 requirement in `README.md`

- **Status:** NEEDS ISSUE APPROVAL (per `AI_POLICY.md` if AI-assisted; READY for human-authored typo fix per `CONTRIBUTING.md`)
- **AI / Contribution Policy:** `CONTRIBUTING.md` (line 4) notes "For clear bug-fixes / typos etc. just submit a PR." However, `AI_POLICY.md` (lines 1-6) states that AI-generated PRs are only accepted if they: (1) fill in the PR template, (2) identify the PR as AI-generated with the agent name, and (3) link to an issue or discussion where a solution has been approved by `@willmcgugan`.
- **1-line bug description:** `README.md` states Rich requires Python 3.8 or later, whereas `pyproject.toml` requires Python `>=3.10`.
- **Doc file & line:** `README.md:42`
- **Exact code evidence:**
  - `pyproject.toml:9`: `requires-python = ">=3.10"` (and `classifiers` on lines 18-23 list Python 3.10 through 3.15).
  - `README.md:42`: `Rich works with Linux, macOS and Windows. True color / emoji works with new Windows Terminal, classic terminal is limited to 16 colors. Rich requires Python 3.8 or later.`

## Minimal Unified Diff Preview

```diff
--- a/README.md
+++ b/README.md
@@ -39,7 +39,7 @@
 
 ## Compatibility
 
-Rich works with Linux, macOS and Windows. True color / emoji works with new Windows Terminal, classic terminal is limited to 16 colors. Rich requires Python 3.8 or later.
+Rich works with Linux, macOS and Windows. True color / emoji works with new Windows Terminal, classic terminal is limited to 16 colors. Rich requires Python 3.10 or later.
```
