# DockDesk v4 Stage 3 Precision Measurement (Baseline)

Sampled **415** findings (`seed=42`, up to 30 `error` and 10 `warning` per repo across 13 repos).

## Overall Precision

| Severity | TP | FP | UNCLEAR | n (TP+FP) | Precision |
|---|---:|---:|---:|---:|---:|
| `error` | 41 | 241 | 3 | 282 | **14.5%** |
| `warning` (strict-only) | 22 | 106 | 2 | 128 | **17.2%** |

## Precision by Rule and Severity

| Severity | Rule | TP | FP | UNCLEAR | n (TP+FP) | Precision | Status |
|---|---|---:|---:|---:|---:|---:|---|
| `error` | `cli_command` | 7 | 60 | 1 | 67 | 10.4% | FAIL (<80%, n>=10) |
| `error` | `cli_flag` | 8 | 3 | 0 | 11 | 72.7% | FAIL (<80%, n>=10) |
| `error` | `config_key` | 0 | 52 | 0 | 52 | 0.0% | FAIL (<80%, n>=10) |
| `error` | `env_var` | 10 | 50 | 2 | 60 | 16.7% | FAIL (<80%, n>=10) |
| `error` | `file_path` | 6 | 46 | 0 | 52 | 11.5% | FAIL (<80%, n>=10) |
| `error` | `link` | 10 | 21 | 0 | 31 | 32.3% | FAIL (<80%, n>=10) |
| `error` | `version` | 0 | 9 | 0 | 9 | 0.0% | ok |
| `warning` | `cli_flag` | 7 | 63 | 2 | 70 | 10.0% | ok |
| `warning` | `env_var` | 15 | 43 | 0 | 58 | 25.9% | ok |

## Error Precision by Repo

| Repo | TP | FP | UNCLEAR | n (TP+FP) | Precision |
|---|---:|---:|---:|---:|---:|
| pydantic/pydantic-ai | 1 | 28 | 1 | 29 | 3.4% |
| openai/openai-agents-python | 0 | 30 | 0 | 30 | 0.0% |
| modelcontextprotocol/python-sdk | 0 | 30 | 0 | 30 | 0.0% |
| simonw/llm | 0 | 30 | 0 | 30 | 0.0% |
| mitmproxy/mitmproxy | 0 | 30 | 0 | 30 | 0.0% |
| modelcontextprotocol/typescript-sdk | 0 | 30 | 0 | 30 | 0.0% |
| vercel/ai | 2 | 28 | 0 | 30 | 6.7% |
| sst/opencode | 1 | 27 | 2 | 28 | 3.6% |
| tj/commander.js | 7 | 0 | 0 | 7 | 100.0% |
| httpie/cli | 0 | 4 | 0 | 4 | 0.0% |
| pre-commit/pre-commit | 0 | 1 | 0 | 1 | 0.0% |
| Textualize/rich | 0 | 3 | 0 | 3 | 0.0% |
| srivatsa-source/dockdesk | 30 | 0 | 0 | 30 | 100.0% |

## UNCLEAR / Low-Confidence Items for Human Review

- `pydantic/pydantic-ai` `clai/README.md:90` (`error` `cli_command`, verdict=UNCLEAR, conf=low): `clai web`: no such clai subcommand `web` — needs manual check against dynamic/experimental runtime handler | DOC: "clai web -m openai:gpt-5.2" | EV: ".github/scripts/agent_provider_health.py:1866 -> check = commands.add_parser('check', help='check incident sta"
- `mitmproxy/mitmproxy` `mitmproxy/platform/windows.py:555` (`warning` `cli_flag`, verdict=UNCLEAR, conf=low): undocumented CLI flag --local defined at mitmproxy/platform/windows.py:555 — needs manual doc search for strict warning | DOC: "@click.option(" | EV: "mitmproxy/platform/windows.py:555 -> @click.option("
- `mitmproxy/mitmproxy` `mitmproxy/tools/cmdline.py:16` (`warning` `cli_flag`, verdict=UNCLEAR, conf=low): undocumented CLI flag --commands defined at mitmproxy/tools/cmdline.py:16 — needs manual doc search for strict warning | DOC: "parser.add_argument(" | EV: "mitmproxy/tools/cmdline.py:16 -> parser.add_argument("
- `sst/opencode` `services/site/src/docs/v1/content/da/cli.mdx:571` (`error` `env_var`, verdict=UNCLEAR, conf=low): env var OPENCODE_EXPERIMENTAL_DISABLE_FILEWATCHER is not read in code (code reads OPENCODE_DISABLE_FILEWATCHER at packages/cli/src/server-process.ts:145). did you mean OPENCODE_DISABLE_FILEWATCHER? — needs manual check against dynamic/experimental runtime handler | DOC: "| `OPENCODE_EXPERIMENTAL_DISABLE_FILEWATCHER`     | boolean | Deaktiver filovervågning                        " | EV: "packages/cli/src/server-process.ts:145 -> filewatcher: !truthy(process.env.OPENCODE_FILEWATCHER_DISABLE ?? pro"
- `sst/opencode` `services/site/src/docs/v1/content/ja/cli.mdx:576` (`error` `env_var`, verdict=UNCLEAR, conf=low): env var OPENCODE_EXPERIMENTAL_PARALLEL is not read in code (code reads OPENCODE_PRINT_LOGS at packages/cli/src/framework/runtime.ts:98). did you mean OPENCODE_PRINT_LOGS? — needs manual check against dynamic/experimental runtime handler | DOC: "| `OPENCODE_EXPERIMENTAL_PARALLEL`                | ブール値 | 並列 Web 検索実行を有効にする                    |" | EV: "packages/cli/src/framework/runtime.ts:98 -> if (yield* PrintLogs) process.env.OPENCODE_PRINT_LOGS = "1""
