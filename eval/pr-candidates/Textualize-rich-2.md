# PR Candidate: `Textualize/rich` #2 — Outdated Python 3.8.0 requirement in `docs/source/introduction.rst`

- **Status:** NEEDS ISSUE APPROVAL (per `AI_POLICY.md` if AI-assisted; READY for human-authored typo fix per `CONTRIBUTING.md`)
- **AI / Contribution Policy:** `CONTRIBUTING.md` (line 4) allows clear bug-fixes / typos via direct PR, while `AI_POLICY.md` (lines 1-6) requires AI-generated PRs to fill in the PR template, disclose the agent name, and link to an issue/discussion approved by `@willmcgugan`.
- **1-line bug description:** `docs/source/introduction.rst` states Rich requires Python 3.8.0 and above, whereas `pyproject.toml` requires Python `>=3.10`.
- **Doc file & line:** `docs/source/introduction.rst:15`
- **Exact code evidence:**
  - `pyproject.toml:9`: `requires-python = ">=3.10"`
  - `docs/source/introduction.rst:15`: `Rich requires Python 3.8.0 and above.`

## Minimal Unified Diff Preview

```diff
--- a/docs/source/introduction.rst
+++ b/docs/source/introduction.rst
@@ -12,7 +12,7 @@
 
 On Windows both the (ancient) cmd.exe terminal is supported and the new `Windows Terminal <https://github.com/microsoft/terminal/releases>`_. The latter has much improved support for color and style.
 
-Rich requires Python 3.8.0 and above.
+Rich requires Python 3.10.0 and above.
```
