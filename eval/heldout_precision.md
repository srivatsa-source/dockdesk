# Held-Out Set Final Precision (8 Repos, Post-Stage 9 Fixes)

Sampled **24** `error` findings (`seed=42`, cap 30/repo) after general Stage 9 FP fixes (up from **25.7%** raw / **38.3%** deduped on the initial untuned run).

- **Overall RAW:** 19/24 = **79.2%** (Wilson 95% CI: [59.5%, 90.8%])
- **Overall DEDUPED:** 19/24 = **79.2%** (Wilson 95% CI: [59.5%, 90.8%])

## Per-Repo Breakdown

| Repo | Total Errors | Raw TP | Raw FP | Raw n | Raw Prec (95% CI) | Dedup TP | Dedup FP | Dedup n | Dedup Prec (95% CI) |
|---|---:|---:|---:|---:|---|---:|---:|---:|---|
| `simonw/datasette` | 0 | 0 | 0 | 0 | n/a | 0 | 0 | 0 | n/a |
| `pallets/flask` | 0 | 0 | 0 | 0 | n/a | 0 | 0 | 0 | n/a |
| `google-gemini/gemini-cli` | 17 | 15 | 2 | 17 | 88.2% [65.7%, 96.7%] | 15 | 2 | 17 | 88.2% [65.7%, 96.7%] |
| `cline/cline` | 5 | 3 | 2 | 5 | 60.0% [23.1%, 88.2%] | 3 | 2 | 5 | 60.0% [23.1%, 88.2%] |
| `honojs/hono` | 1 | 0 | 1 | 1 | 0.0% [0.0%, 79.3%] | 0 | 1 | 1 | 0.0% [0.0%, 79.3%] |
| `cli/cli` | 0 | 0 | 0 | 0 | n/a | 0 | 0 | 0 | n/a |
| `charmbracelet/glow` | 1 | 1 | 0 | 1 | 100.0% [20.7%, 100.0%] | 1 | 0 | 1 | 100.0% [20.7%, 100.0%] |
| `goreleaser/goreleaser` | 0 | 0 | 0 | 0 | n/a | 0 | 0 | 0 | n/a |

## Per-Rule Raw Precision

| Rule | TP | FP | n | Precision (95% CI) |
|---|---:|---:|---:|---|
| `cli_command` | 1 | 1 | 2 | 50.0% [9.5%, 90.5%] |
| `file_path` | 2 | 3 | 5 | 40.0% [11.8%, 76.9%] |
| `link` | 15 | 0 | 15 | 100.0% [79.6%, 100.0%] |
| `version` | 1 | 1 | 2 | 50.0% [9.5%, 90.5%] |
