# PR Candidate: `pydantic/pydantic-ai` #1 — Stale `tests/menu_script.py` path in `AGENTS.md`

- **Status:** READY
- **AI / Contribution Policy:** `docs/contributing.md` ("Trivial fixes", lines 22-24) states: "Typos, broken links, small doc improvements, obvious one-line fixes: just open a PR. No issue needed." `AGENTS.md` (line 88) notes: "Never add yourself (Claude) as a co-author on commits."
- **1-line bug description:** `src/pydantic_ai_pax/AGENTS.md` references `tests/menu_script.py`, which lives at `tests/pax/menu_script.py`.
- **Doc file & line:** `src/pydantic_ai_pax/AGENTS.md:368`
- **Exact code evidence:**
  - `tests/menu_script.py` does not exist (`Test-Path` -> `False`).
  - `tests/pax/menu_script.py` exists (`tests/pax/menu_script.py:1`: `"""Scripted widget runners so menus can be driven without a terminal."""`), matching `tests/pax/dialog_script.py` cited three lines later in the same bullet (`src/pydantic_ai_pax/AGENTS.md:371`).

## Minimal Unified Diff Preview

```diff
--- a/src/pydantic_ai_pax/AGENTS.md
+++ b/src/pydantic_ai_pax/AGENTS.md
@@ -365,7 +365,7 @@
   menu worker between widgets, or ask with `Dialogs.text(multiline=True)` from a
   settings menu action, which the web UI shows as a text area. Do not write another editor.
 - Widget runners are a `Runners` value passed into the loops; tests pass
-  scripted ones (`tests/menu_script.py`). Only the real `widget.run()`
+  scripted ones (`tests/pax/menu_script.py`). Only the real `widget.run()`
   one-liners are `no cover`. Code that asks through `Dialogs` (settings menu
   actions, `plugins/keys.py`, `plugins/sign_in.py`) is tested with
   `tests/pax/dialog_script.py`'s `ScriptedDialogs` instead.
```
