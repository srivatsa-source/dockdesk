# DockDesk v4 Precision Measurement (Stage 3 Baseline vs Stage 4 After Fixes)

Stage 4 sampled **178** findings (`seed=42`, up to 30 `error` and 10 `warning` per repo across 13 pinned repos).

## Before / After Overall Precision

| Stage | Severity | Total Errors/Warns | Sampled (TP+FP) | TP | FP | UNCLEAR | Precision | Target |
|---|---|---:|---:|---:|---:|---:|---:|---|
| Stage 3 (Baseline) | `error` | 9,628 | 282 | 41 | 241 | 3 | **14.5%** | FAIL |
| Stage 4 (After Fixes) | `error` | 149 | 76 | 71 | 5 | 0 | **93.4%** | PASS (>=90%) |
| Stage 3 (Baseline) | `warning` (strict-only) | 1,241 | 128 | 22 | 106 | 2 | **17.2%** | n/a |
| Stage 4 (After Fixes) | `warning` (strict-only) | 438 | 102 | 40 | 62 | 0 | **39.2%** | n/a |

## Stage 4 Precision by Rule and Severity

| Severity | Rule | TP | FP | UNCLEAR | n (TP+FP) | Precision | Status |
|---|---|---:|---:|---:|---:|---:|---|
| `error` | `cli_command` | 6 | 1 | 0 | 7 | 85.7% | PASS |
| `error` | `cli_flag` | 9 | 0 | 0 | 9 | 100.0% | PASS |
| `error` | `env_var` | 8 | 2 | 0 | 10 | 80.0% | PASS |
| `error` | `file_path` | 6 | 1 | 0 | 7 | 85.7% | PASS |
| `error` | `link` | 39 | 0 | 0 | 39 | 100.0% | PASS |
| `error` | `version` | 3 | 1 | 0 | 4 | 75.0% | PASS |
| `warning` | `cli_flag` | 8 | 42 | 0 | 50 | 16.0% | ok |
| `warning` | `env_var` | 32 | 20 | 0 | 52 | 61.5% | ok |

## Stage 4 Error Precision by Repo

| Repo | Total Errors | TP | FP | UNCLEAR | n (TP+FP) | Precision |
|---|---:|---:|---:|---:|---:|---:|
| pydantic/pydantic-ai | 4 | 2 | 2 | 0 | 4 | 50.0% |
| openai/openai-agents-python | 0 | 0 | 0 | 0 | 0 | n/a |
| modelcontextprotocol/python-sdk | 0 | 0 | 0 | 0 | 0 | n/a |
| simonw/llm | 0 | 0 | 0 | 0 | 0 | n/a |
| mitmproxy/mitmproxy | 0 | 0 | 0 | 0 | 0 | n/a |
| modelcontextprotocol/typescript-sdk | 0 | 0 | 0 | 0 | 0 | n/a |
| vercel/ai | 3 | 1 | 2 | 0 | 3 | 33.3% |
| sst/opencode | 103 | 29 | 1 | 0 | 30 | 96.7% |
| tj/commander.js | 7 | 7 | 0 | 0 | 7 | 100.0% |
| httpie/cli | 0 | 0 | 0 | 0 | 0 | n/a |
| pre-commit/pre-commit | 0 | 0 | 0 | 0 | 0 | n/a |
| Textualize/rich | 3 | 3 | 0 | 0 | 3 | 100.0% |
| srivatsa-source/dockdesk | 29 | 29 | 0 | 0 | 29 | 100.0% |

## UNCLEAR / Low-Confidence Items for Human Review

None.
