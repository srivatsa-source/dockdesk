# PR Candidate: `pydantic/pydantic-ai` #2 — Stale `tests/test_settings_compatibility.py` path in `AGENTS.md`

- **Status:** READY
- **AI / Contribution Policy:** `docs/contributing.md` ("Trivial fixes", lines 22-24) states: "Typos, broken links, small doc improvements, obvious one-line fixes: just open a PR. No issue needed." `AGENTS.md` (line 88) notes: "Never add yourself (Claude) as a co-author on commits."
- **1-line bug description:** `src/pydantic_ai_pax/AGENTS.md` instructs agents to add regression tests to `tests/test_settings_compatibility.py`, which moved to `tests/pax/test_settings_compatibility.py`.
- **Doc file & line:** `src/pydantic_ai_pax/AGENTS.md:485`
- **Exact code evidence:**
  - `tests/test_settings_compatibility.py` does not exist (`Test-Path` -> `False`).
  - `tests/pax/test_settings_compatibility.py` exists (`tests/pax/test_settings_compatibility.py:1`: `"""Settings survive upgrades, branch switches, and rejected operations."""`).

## Minimal Unified Diff Preview

```diff
--- a/src/pydantic_ai_pax/AGENTS.md
+++ b/src/pydantic_ai_pax/AGENTS.md
@@ -482,7 +482,7 @@
 - Adding a setting needs no API compatibility waiver: `SETTING_FIELDS` and
   `STRING_SETTINGS` are `growing_collections` in `.github/api-compatibility-allowlist.json`.
   Removing or renaming one still needs a deprecation and a waiver.
-- Add regression cases to `tests/test_settings_compatibility.py` and affected CLI
+- Add regression cases to `tests/pax/test_settings_compatibility.py` and affected CLI
   tests using the previous stored format. Keep historical fixtures unchanged;
   do not regenerate them with current models or rewrite them to make a change pass.
```
