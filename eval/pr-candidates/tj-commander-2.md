# PR Candidate: `tj/commander.js` #2 — Broken fullwidth-parentheses anchor in `Readme_zh-CN.md`

- **Status:** `SKIP`
- **AI / Contribution Policy (`SKIP` reason):** `CONTRIBUTING.md` (lines 17-21) and `AI_POLICY.md` (lines 9-13) prohibit unsolicited PRs ("Don't open a Pull Request unless invited to do so by a maintainer") and AI-generated PRs. Marked `SKIP`.
- **1-line bug description:** `Readme_zh-CN.md` TOC links `#独立的可执行（子）命令` (URL-encoded fullwidth parens), whereas GitHub strips fullwidth parentheses to `#独立的可执行子命令`.
- **Doc file & line:** `Readme_zh-CN.md:30`
- **Exact code evidence:**
  - `Readme_zh-CN.md:30`: `- [独立的可执行（子）命令](#%E7%8B%AC%E7%AB%8B%E7%9A%84%E5%8F%AF%E6%89%A7%E8%A1%8C%EF%BC%88%E5%AD%90%EF%BC%89%E5%91%BD%E4%BB%A4)`
  - `Readme_zh-CN.md:652`: `### 独立的可执行（子）命令` -> GitHub heading slug strips `（` and `）`, producing `#独立的可执行子命令`.

## Minimal Unified Diff Preview

```diff
--- a/Readme_zh-CN.md
+++ b/Readme_zh-CN.md
@@ -27,7 +27,7 @@
       - [其他参数配置](#%E5%85%B6%E4%BB%96%E5%8F%82%E6%95%B0%E9%85%8D%E7%BD%AE)
       - [自定义参数处理](#%E8%87%AA%E5%AE%9A%E4%B9%89%E5%8F%82%E6%95%B0%E5%A4%84%E7%90%86)
     - [处理函数](#%E5%A4%84%E7%90%86%E5%87%BD%E6%95%B0)
-    - [独立的可执行（子）命令](#%E7%8B%AC%E7%AB%8B%E7%9A%84%E5%8F%AF%E6%89%A7%E8%A1%8C%EF%BC%88%E5%AD%90%EF%BC%89%E5%91%BD%E4%BB%A4)
+    - [独立的可执行（子）命令](#%E7%8B%AC%E7%AB%8B%E7%9A%84%E5%8F%AF%E6%89%A7%E8%A1%8C%E5%AD%90%E5%91%BD%E4%BB%A4)
     - [生命周期钩子](#%E7%94%9F%E5%91%BD%E5%91%A8%E6%9C%9F%E9%92%A9%E5%AD%90)
```
