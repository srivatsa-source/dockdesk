# Stage 10 Held-Out Round 2 — Untuned Baseline (`rules-frozen` / `ee08d25`)

## Per-Repo Precision (Errors only)

| Repo | Raw TP/n | Raw Precision | Raw 95% Wilson CI | Dedup TP/n | Dedup Precision | Dedup 95% Wilson CI |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `pallets/click` | 0/0 | - | - | 0/0 | - | - |
| `tiangolo/typer` | 0/0 | - | - | 0/0 | - | - |
| `encode/httpx` | 10/10 | 100.0% | [72.2%, 100.0%] | 7/7 | 100.0% | [64.6%, 100.0%] |
| `python-poetry/poetry` | 0/2 | 0.0% | [0.0%, 65.8%] | 0/2 | 0.0% | [0.0%, 65.8%] |
| `yargs/yargs` | 0/0 | - | - | 0/0 | - | - |
| `Textualize/textual` | 3/11 | 27.3% | [9.7%, 56.6%] | 3/11 | 27.3% | [9.7%, 56.6%] |
| `Aider-AI/aider` | 0/12 | 0.0% | [0.0%, 24.2%] | 0/9 | 0.0% | [0.0%, 29.9%] |
| `langchain-ai/langchain` | 0/2 | 0.0% | [0.0%, 65.8%] | 0/2 | 0.0% | [0.0%, 65.8%] |
| **Total** | **13/37** | **35.1%** | **[21.8%, 51.2%]** | **10/31** | **32.3%** | **[18.6%, 49.9%]** |

## Per-Rule Precision (Errors only)

| Rule (`kind`) | Raw TP/n | Raw Precision | Raw 95% Wilson CI | Dedup TP/n | Dedup Precision | Dedup 95% Wilson CI |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `cli_command` | 1/3 | 33.3% | [6.1%, 79.2%] | 1/3 | 33.3% | [6.1%, 79.2%] |
| `env_var` | 0/2 | 0.0% | [0.0%, 65.8%] | 0/2 | 0.0% | [0.0%, 65.8%] |
| `file_path` | 0/1 | 0.0% | [0.0%, 79.3%] | 0/1 | 0.0% | [0.0%, 79.3%] |
| `link` | 9/25 | 36.0% | [20.2%, 55.5%] | 8/21 | 38.1% | [20.8%, 59.1%] |
| `version` | 3/6 | 50.0% | [18.8%, 81.2%] | 1/4 | 25.0% | [4.6%, 69.9%] |

## Root-Cause Breakdown of Raw FPs

- `jekyll_html_output_link`: 9
- `pymdownx_snippets_include`: 5
- `Hypothetical_user_project_version`: 2
- `configargparse_auto_env_var_prefix`: 2
- `makefile_multi_target_rule`: 2
- `mkdocstrings_generated_anchor`: 1
- `mkdocstrings_autoref`: 1
- `external_upstream_repo_path`: 1
- `prerequisite_tool_version_prose`: 1
