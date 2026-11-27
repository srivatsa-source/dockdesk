# PR Candidate: `vercel/ai` #1 — Broken relative link `./.env.local.example` in `next-openai-telemetry`

- **Status:** READY
- **AI / Contribution Policy:** `CONTRIBUTING.md` (lines 13-15) explicitly welcomes pull requests that "Fix documentation, examples, or typos."
- **1-line bug description:** `examples/next-openai-telemetry/app/README.md` links to `./.env.local.example`, while `.env.local.example` lives one directory higher (`../.env.local.example`).
- **Doc file & line:** `examples/next-openai-telemetry/app/README.md:31`
- **Exact code evidence:**
  - `examples/next-openai-telemetry/app/` contains `api`, `favicon.ico`, `globals.css`, `layout.tsx`, `page.tsx`, `README.md` (no `.env.local.example`).
  - `examples/next-openai-telemetry/.env.local.example` exists at the parent directory (`examples/next-openai-telemetry/.env.local.example`).

## Minimal Unified Diff Preview

```diff
--- a/examples/next-openai-telemetry/app/README.md
+++ b/examples/next-openai-telemetry/app/README.md
@@ -28,7 +28,7 @@
 
 1. Sign up at [OpenAI's Developer Platform](https://platform.openai.com/signup).
 2. Go to [OpenAI's dashboard](https://platform.openai.com/account/api-keys) and create an API KEY.
-3. Set the required OpenAI environment variable as the token value as shown [the example env file](./.env.local.example) but in a new file called `.env.local`
+3. Set the required OpenAI environment variable as the token value as shown [the example env file](../.env.local.example) but in a new file called `.env.local`
 4. `pnpm install` to install the required dependencies.
 5. `pnpm dev` to launch the development server.
```
