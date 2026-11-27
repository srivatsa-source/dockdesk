# PR Candidate: `sst/opencode` #2 — Untranslated `#dependencies` anchor in French `plugins.mdx`

- **Status:** READY (base branch `dev`, title `docs(site): fix French plugins #dépendances anchor`)
- **AI / Contribution Policy:** `CONTRIBUTING.md` welcomes documentation improvements (line 10), exempts docs PRs from linked issues (line 80), targets the `dev` branch (line 84), requires brief human-written PR explanations (line 96), and uses conventional titles (line 100).
- **1-line bug description:** `services/site/src/docs/v1/content/fr/plugins.mdx` links `[Dépendances](#dependencies)`, but the heading on line 73 is translated to `### Dépendances` (`#dépendances`).
- **Doc file & line:** `services/site/src/docs/v1/content/fr/plugins.mdx:50`
- **Exact code evidence:**
  - `services/site/src/docs/v1/content/fr/plugins.mdx:50`: `... (voir [Dépendances](#dependencies)), ou publier ...`
  - `services/site/src/docs/v1/content/fr/plugins.mdx:73`: `### Dépendances` (slugifies to `#dépendances`; no `#dependencies` heading exists in the file).

## Minimal Unified Diff Preview

```diff
--- a/services/site/src/docs/v1/content/fr/plugins.mdx
+++ b/services/site/src/docs/v1/content/fr/plugins.mdx
@@ -47,7 +47,7 @@
 
 Les **plugins npm** sont installés automatiquement à l'aide de Bun au démarrage. Les packages et leurs dépendances sont mis en cache dans `~/.cache/opencode/node_modules/`.
 
-Les **plugins locaux** sont chargés directement depuis le répertoire des plugins. Pour utiliser des packages externes, vous devez créer un `package.json` dans votre répertoire de configuration (voir [Dépendances](#dependencies)), ou publier le plugin sur npm et [l'ajouter à votre config](/docs/config#plugins).
+Les **plugins locaux** sont chargés directement depuis le répertoire des plugins. Pour utiliser des packages externes, vous devez créer un `package.json` dans votre répertoire de configuration (voir [Dépendances](#dépendances)), ou publier le plugin sur npm et [l'ajouter à votre config](/docs/config#plugins).
```
