# PR Candidate: `sst/opencode` #1 — Broken `./examples` link in `packages/http-recorder/README.md`

- **Status:** READY (base branch `dev`, title `docs(http-recorder): remove missing ./examples reference` or point to tests)
- **AI / Contribution Policy:** `CONTRIBUTING.md` lists "Documentation improvements" as most likely accepted (line 10), exempts docs PRs from the linked-issue check (line 80), asks PRs to base on `dev` (line 84), keep descriptions brief and human-written (line 96), and use conventional titles (`docs(scope): summary`, line 100).
- **1-line bug description:** `packages/http-recorder/README.md` links to `./examples`, which does not exist in `packages/http-recorder/`.
- **Doc file & line:** `packages/http-recorder/README.md:228`
- **Exact code evidence:**
  - `packages/http-recorder/` contains `script`, `src`, `test`, `LICENSE`, `package.json`, `README.md`, `tsconfig.json` — there is no `examples/` directory.

## Minimal Unified Diff Preview

```diff
--- a/packages/http-recorder/README.md
+++ b/packages/http-recorder/README.md
@@ -225,8 +225,6 @@
 
 `directory` defaults to `<cwd>/test/fixtures/recordings`.
 
-See [`examples/`](./examples) for complete HTTP and WebSocket examples.
-
 ## Cassettes
```
*(Alternative: point `./examples` to `./test` after maintainer confirmation if integration tests are intended as examples.)*
