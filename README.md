# DockDesk v3.3.0

**Local-First Semantic Documentation Auditor**

Ensure your code and documentation never drift apart without sending a single byte to the cloud.

[![PyPI](https://img.shields.io/pypi/v/dockdesk?color=blue&logo=pypi&logoColor=white)](https://pypi.org/project/dockdesk/)
[![Python 3.11+](https://img.shields.io/pypi/pyversions/dockdesk)](https://pypi.org/project/dockdesk/)
[![GitHub Action](https://img.shields.io/badge/GitHub%20Action-Ready-2088FF?logo=github-actions)](https://github.com/srivatsa-source/dockdesk)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Powered By: Ollama](https://img.shields.io/badge/Neural%20Engine-Ollama-blue)](https://ollama.com)

---

## Table of Contents

- [Overview](#overview)
- [What's New in v3.0.0](#whats-new-in-v300)
- [Architecture](#architecture)
- [Quick Start](#quick-start)
- [Model Selection](#model-selection)
- [CLI Reference](#cli-reference)
- [GitHub Actions Integration](#github-actions-integration)
- [Configuration](#configuration)
- [Roadmap](#roadmap)
- [Contributing](#contributing)
- [License](#license)

---

## Overview

DockDesk is a semantic auditor that runs entirely on your local machine or CI runner. Instead of checking for typos, it reads your **code logic** and compares it against your **documentation claims**.

If your code uses `os.getenv('API_KEY')` but your README says "Hardcode your key", DockDesk will:

1. Flag the semantic drift
2. Analyze the discrepancy
3. Auto-generate a fix for your documentation

### Problems Solved

| Problem | Solution |
|---------|----------|
| **Privacy Risks** | Runs 100% locally via Ollama. No cloud API calls. |
| **Documentation Rot** | Semantic analysis catches drift that static tools miss. |
| **Infrastructure Cost** | No API credits. Efficient SLMs run on standard hardware. |

---

## What's New in v3.3.0

| Feature | Description |
|---------|-------------|
| **Differential Git-Diff Analysis** | Audit speed is massively improved by exclusively targeting modified files. |
| **SQLite Persistence** | Audit state is now persistently cached in SQLite for resilient re-runs. |
| **Dashboard Settings Panel** | Manage audit configuration (`dockdesk.yml`) and auto-tune/turbo flags directly from a new settings page in the React dashboard. |
| **In-Dashboard Model Pulling** | Select any audit-suitable model and instantly pull it locally via Ollama without leaving the dashboard UI. |
| **Sequential Knowledge Graph** | Replaced the cluttered radial graph with a VS Code-style collapsible directory tree, complete with search, entry point quick-nav, and a mini-graph for selected node connections. |

## What's New in v3.0.0

| Feature | Description |
|---------|-------------|
| Natural-Language CLI | Running `dockdesk` with no args now opens a chat-style command interface for audit, dashboard, and workspace actions |
| Target Picker | Audit prompts now accept either a file or folder target, with folder browsing as a fallback |
| Profiles + Completion | Built-in profile management and shell completion setup via `dockdesk profile` and `dockdesk completion` |
| Launcher Commands | Open the React dashboard, start the Rich TUI, or run the Discord bot from the CLI |
| Model Rotation | `--rotate-models` round-robins local audit-suitable models per file |
| Export Upgrades | Dashboard exports now include quick Excel, CSV, and print-friendly PDF output |

## What's New in v3.0.1

Changelog (patch release):

| Fix | Description |
|------|-------------|
| **CLI: Audit discovery** | Resolved interactive prompt regressions so NLP-specified folder targets run non-interactively when provided (fixes `--auto-tune` NLP workflows). |
| **Runtime: cache & pool initialization** | Fixed NameError crashes by making cache / Ollama pool instantiation defensive and scoped per-run. This prevents cross-run contamination and crashes during audit pipeline execution. |
| **Stability** | Improved error handling during LLM subprocess reads to avoid crashes from unexpected encodings; further decoding hardening is planned. |


## What's New in v2.3

| Feature | Description |
|---------|-------------|
| **📏 Custom Rule Engine** | `--rules` flag injects team-specific audit rules into LLM prompts |
| Benchmark Suite | Golden-set test fixtures with precision/recall/F1 scoring (100% / 71% / 83%) |
| CLI UI Refresh | Cyan-themed banner, color-coded results table, verdict panel (CLEAN/REVIEW/UNSAFE) |
| Force Full Scan | `--force-full-scan` bypasses git/merkle diff to audit ALL files |
| **🐞 Workspace Scoping Fix** | Git diff now correctly scopes to subdirectories |
| SARIF Output | `--format sarif` for IDE integration + GitHub Code Scanning |
| PDF Export | Dashboard "Export PDF" button via print CSS |
| **🌳 AST-Aware RAG** | Language-specific code splitting for 20+ file types |

### Previous (v2.2)

| Feature | Description |
|---------|-------------|
| 7B Default Model | Upgraded from 3B to `qwen2.5-coder:7b` for dramatically better accuracy |
| SKIP Status | Undocumented files are now SKIPped instead of false-FAILed |
| Smarter Pipeline | Rewritten prompts, reasoning overrides, and parse fallbacks eliminate false positives |
| n8n-Style Dashboard | Modern dark-theme dashboard with collapsible sidebar |
| Composite Action | 10x faster GitHub Action — no Docker build (~30s vs ~4min) |
| **Model Freedom** | Choose any Ollama model with LOC-based auto-tuning |
| **One-Click Fixes** | Auto-apply documentation fixes with `--fix` |
| **SARIF Output** | IDE integration for VS Code |
| **Faster Audits** | Git diff scoping, parallel LLM calls, cached RAG |
| **pip install** | `pip install dockdesk` — works on any system, no cloning needed |
| **Git URL Audits** | Audit any repo by URL: `dockdesk audit -w https://github.com/...` |
| **Turbo Mode** | `--turbo` flag for maximum speed (parallel + fast + skip-rag) |

---

## Architecture

```mermaid
flowchart LR
    subgraph INSTALL["⬇️ &nbsp; Install"]
        direction TB
        PIP["<b>pip install dockdesk</b>"]
        SETUP["dockdesk setup"]
        PIP --> SETUP
    end

    subgraph INPUT["Input"]
        direction TB
        LOCAL["Local path"]
        GITURL["Git URL"]
    end

    INSTALL -.->|run| INPUT

    subgraph PIPELINE["⚙️ &nbsp; Audit Pipeline"]
        direction TB

        DISCOVER["Discovery<br/><i>files · .gitignore · git-diff</i>"]
        MERKLE["Integrity & Cache<br/><i>Git-diff / SQLite Persistence</i>"]
        RAG["RAG Context<br/><i>AST-aware splitting · ChromaDB</i>"]
        CODE["Code Analysis<br/><i>Qwen Coder SLM</i>"]
        REASON["Reasoning<br/><i>DeepSeek-R1</i>"]
        REPORT["Report"]

        DISCOVER --> MERKLE --> RAG --> CODE --> REASON --> REPORT
    end

    subgraph RULES["📏 &nbsp; Custom Rules"]
        direction TB
        CRULES["--rules flag"]
        CONFIG["dockdesk.yml"]
    end

    CRULES & CONFIG -.->|inject| CODE

    LOCAL & GITURL --> DISCOVER

    subgraph OUTPUT["📤 &nbsp; Output"]
        direction TB
        MD["Markdown"]
        SARIF["SARIF"]
        JSON["📋 JSON"]
        FIX["✏️ Auto-Fixes"]
        DASH["Dashboard"]
        PDF["PDF Export"]
    end

    REPORT --> MD & SARIF & JSON & FIX & DASH & PDF

    subgraph OLLAMA["🦙 &nbsp; Ollama"]
        direction TB
        OL_LOCAL["localhost:11434"]
        OL_POOL["Distributed pool"]
    end

    CODE <-->|inference| OLLAMA
    REASON <-->|inference| OLLAMA

    subgraph CICD["🤖 &nbsp; GitHub Actions"]
        GHA["srivatsa-source/<br/>dockdesk@main"]
    end

    GHA -.->|triggers| DISCOVER

    %% Styles
    style INSTALL fill:#1a1a2e,stroke:#16213e,color:#e8f5e9,stroke-width:2px
    style INPUT fill:#1a1a2e,stroke:#16213e,color:#fff3e0,stroke-width:2px
    style PIPELINE fill:#0f3460,stroke:#16213e,color:#e1f5fe,stroke-width:2px
    style OUTPUT fill:#1a1a2e,stroke:#16213e,color:#fce4ec,stroke-width:2px
    style OLLAMA fill:#533483,stroke:#16213e,color:#f3e5f5,stroke-width:2px
    style CICD fill:#1a1a2e,stroke:#16213e,color:#e8eaf6,stroke-width:2px

    style PIP fill:#2e7d32,stroke:#1b5e20,color:#fff,rx:8
    style SETUP fill:#388e3c,stroke:#2e7d32,color:#fff,rx:8
    style LOCAL fill:#e65100,stroke:#bf360c,color:#fff,rx:8
    style GITURL fill:#e65100,stroke:#bf360c,color:#fff,rx:8

    style DISCOVER fill:#0277bd,stroke:#01579b,color:#fff,rx:6
    style MERKLE fill:#0277bd,stroke:#01579b,color:#fff,rx:6
    style RAG fill:#0277bd,stroke:#01579b,color:#fff,rx:6
    style CODE fill:#1565c0,stroke:#0d47a1,color:#fff,rx:6
    style REASON fill:#1565c0,stroke:#0d47a1,color:#fff,rx:6
    style REPORT fill:#00838f,stroke:#006064,color:#fff,rx:6

    style MD fill:#c62828,stroke:#b71c1c,color:#fff,rx:6
    style SARIF fill:#c62828,stroke:#b71c1c,color:#fff,rx:6
    style JSON fill:#c62828,stroke:#b71c1c,color:#fff,rx:6
    style FIX fill:#c62828,stroke:#b71c1c,color:#fff,rx:6
    style DASH fill:#c62828,stroke:#b71c1c,color:#fff,rx:6

    style OL_LOCAL fill:#6a1b9a,stroke:#4a148c,color:#fff,rx:6
    style OL_POOL fill:#6a1b9a,stroke:#4a148c,color:#fff,rx:6
    style GHA fill:#283593,stroke:#1a237e,color:#fff,rx:6
    style RULES fill:#1a1a2e,stroke:#16213e,color:#fff3e0,stroke-width:2px
    style CRULES fill:#6a1b9a,stroke:#4a148c,color:#fff,rx:6
    style CONFIG fill:#6a1b9a,stroke:#4a148c,color:#fff,rx:6
    style PDF fill:#c62828,stroke:#b71c1c,color:#fff,rx:6

    linkStyle default stroke:#64b5f6,stroke-width:2px
```

### Component Overview

| Component | File | Description |
|-----------|------|-------------|
| **Action** | `action.yml` | Composite GitHub Action (no Docker) |
| **CLI** | `src/dockdesk/cli.py` | Main CLI entry point (`dockdesk` command) |
| **Discovery** | `src/dockdesk/discovery.py` | Scans workspace for code and docs |
| **Extract** | `src/dockdesk/extract/markdown.py` | Deterministic claim extraction from Markdown/RST/MDX |
| **Facts** | `src/dockdesk/facts/index.py` | Tree-sitter & manifest fact index |
| **Verify** | `src/dockdesk/verify/engine.py` | Claim verification engine & rules |
| **Store** | `src/dockdesk/store.py` | SQLite claim/evidence link & fact cache |
| **Diff scope** | `src/dockdesk/diff_since.py` | Diff-driven `check --since` / `check --staged` scanner |
| **Impact** | `src/dockdesk/impact.py` | `dockdesk impact --since` impact mapping |
| **MCP** | `src/dockdesk/mcp_server.py` | Stdio MCP server for coding agents |

---

## Quick Start

### Prerequisites
- Python 3.11+
- [Ollama](https://ollama.com/) (Must be running locally: `ollama serve`)
- Git

### Installation & Basic Usage

```bash
# 1. Install DockDesk
pip install .

# 2. Initialize configuration (optional, creates dockdesk.yml)
dockdesk init

# 3. Run your first audit
dockdesk audit .

# 4. View the results summary
dockdesk report
```

## Model Selection

DockDesk auto-tunes model selection based on codebase size (lines of code):

| Codebase Size | Recommended Model | Speed | Memory |
|---------------|-------------------|-------|--------|
| < 5k LOC | `qwen2.5-coder:3b` | Fast | 2GB |
| < 10k LOC | `qwen2.5-coder:7b` | Moderate | 4GB |
| 10-50k LOC | `qwen2.5-coder:14b` | Standard | 8GB |
| > 50k LOC | `codellama:13b` | Thorough | 8GB |

### Supported Models

| Model | Parameters | Best For |
|-------|------------|----------|
| `qwen2.5-coder:1.5b` | 1.5B | Quick scans, CI pipelines |
| `qwen2.5-coder:3b` | 3B | Small projects, fast iteration |
| `qwen2.5-coder:7b` | 7B | **Default — general use, balanced** |
| `qwen2.5-coder:14b` | 14B | Large codebases |
| `codellama:7b` | 7B | Alternative, code-focused |
| `codellama:13b` | 13B | Enterprise audits |
| `deepseek-coder:6.7b` | 6.7B | Documentation heavy |
| `deepseek-coder:33b` | 33B | Maximum accuracy |

### Usage

```bash
# Open the interactive command interface
dockdesk

# Auto-select model based on LOC
dockdesk audit --auto-tune

# Specify model manually
dockdesk audit --model codellama:7b

# Audit a GitHub repo directly
dockdesk audit -w https://github.com/pallets/flask --skip-rag --fast

# Rotate local models per file
dockdesk audit --rotate-models

# List all supported models
dockdesk list-models
```

---

## CLI Reference

### Commands
```bash
# Basic audit
dockdesk audit /path/to/repo

# Auto-tune model and apply fixes
dockdesk audit --auto-tune --fix

# Initialize configuration file
dockdesk init

# View the last audit result
dockdesk report
```

### Options
- `--workspace, -w`: Path to repo (default: `.`)
- `--model, -m`: Code analysis model
- `--reasoning-model`: Risk assessment model
- `--auto-tune`: Auto-select model based on LOC
- `--fix`: Apply suggested fixes automatically
- `--format, -f`: Output format (md, json, sarif)
- `--output, -o`: Output file path
- `--ci`: CI mode (non-interactive, fails on high risk)

### Cloud Providers

You can run DockDesk with cloud provider APIs instead of local Ollama using the `--provider` flag:

| Provider | Command Flag | Requires Env Var | Default Model |
|----------|--------------|------------------|---------------|
| Ollama (Default) | `--provider ollama` | None | `qwen2.5-coder:7b` |
| OpenAI | `--provider openai` | `OPENAI_API_KEY` | `gpt-4o` (override w/ `--model`) |
| Anthropic | `--provider anthropic` | `ANTHROPIC_API_KEY` | `claude-3-5-sonnet-20241022` |

*Note: For privacy, cloud providers are strictly opt-in and will print a guardrail warning when active.*

## Severity and confidence tiers (v4)

Full-repo audits are **advisory**. A BROKEN claim is reported as `warning` unless its rule *condition* has measured precision of at least 90% on labeled data that was not used for tuning. The current non-tuning measurement is the Stage 10 round-3 untuned sample (`eval/heldout3_sample.csv`, 109 labeled findings; round 2 became tuning data after its `broken_link` fixes):

| Condition | TP / n | Precision | Tier |
|---|---:|---:|---|
| `link` broken link | 11 / 20 | 55.0% | warning |
| `link` broken anchor | 0 / 20 | 0.0% | warning |
| `cli_command` unknown command | 0 / 7 | 0.0% | warning |
| `cli_flag` unknown flag | 0 / 16 | 0.0% | warning |
| `env_var` not read | 0 / 20 | 0.0% | warning |
| `file_path` missing | 0 / 6 | 0.0% | warning |
| `version` mismatch | 0 / 20 | 0.0% | warning |
| `config_key`, lockfile mismatch | unmeasured | — | warning |

No condition reaches the threshold, so every finding is a warning and output is advisory (`(advisory)`). Promotion requires ≥90% precision with `n >= 20` on a fresh held-out set. Both full-repo audits and change-scoped runs are advisory: the GitHub Action defaults to `--fail-on never` and reports annotations and a PR comment only, and the pre-commit hook runs `check --staged --fail-on never`. Users who explicitly pass `--fail-on warning` or `--fail-on error` can opt into a blocking exit code.

## GitHub Actions Integration

### Composite Action with `.dockdesk/` Caching

The v4 composite action (`action.yml`) requires no Docker build and no LLM runtime. Pair it with `actions/cache@v4` on `.dockdesk/` so CI runners reuse extracted `file_facts` and `doc_claims` from `.dockdesk/index.sqlite` instead of re-parsing the full codebase on every PR:

```yaml
name: DockDesk Check
on:
  pull_request:
  push:
    branches: [main]

jobs:
  dockdesk:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      pull-requests: write
      security-events: write
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0

      - name: Cache DockDesk index
        uses: actions/cache@v4
        with:
          path: .dockdesk
          key: dockdesk-${{ runner.os }}-${{ github.sha }}
          restore-keys: |
            dockdesk-${{ runner.os }}-

      - name: Run DockDesk
        uses: srivatsa-source/dockdesk@v4
        with:
          since: ${{ github.event_name == 'pull_request' && format('origin/{0}', github.base_ref) || '' }}
```

- When `since` is set, the action still defaults to `--fail-on never`: findings are posted as annotations and a PR comment and do not fail the job.
- On push to `main` (empty `since`), it runs the same advisory full-repo audit and warms the `.dockdesk/` cache for downstream PRs.

### Action Inputs (`action.yml`)

| Input | Default | Description |
|-------|---------|-------------|
| `paths` | `''` | Optional space-separated doc paths to check |
| `strict` | `'false'` | Warn on undocumented CLI flags and env vars |
| `fail-on` | `'never'` | Threshold (`error`, `warning`, `never`); defaults to advisory (`never`) |
| `since` | `''` | Optional git ref; diff-driven checks flag docs referencing removed/renamed identifiers |
| `sarif-file` | `'dockdesk.sarif'` | Path to write SARIF 2.1.0 output |
| `upload-sarif` | `'true'` | Upload SARIF results to GitHub Code Scanning |
| `comment-on-pr` | `'true'` | Post or update a single PR comment with fix suggestions |
| `github-token` | `${{ github.token }}` | GitHub token for PR comments |

---

## Configuration

### Configuration File

Create `dockdesk.yml` in your project root:

```yaml
# Model Selection
model: qwen2.5-coder:7b
auto_tune: false
temperature: 0.1

# Behavior
auto_fix: false
fix_code: false

# Output
output_format: md
fail_on_risk: HIGH

# Dashboard
enable_changelog: true
```

### Environment Variables

DockDesk v4 requires zero environment configuration for local CLI runs. Optional integrations use:

| Variable | Description |
|----------|-------------|
| `DOCKDESK_WORKSPACE` | Optional workspace override for the MCP server (`src/dockdesk/mcp_server.py`) |
| `GITHUB_TOKEN` | GitHub Actions token for upserting PR comments (`src/dockdesk/report/github.py`) |

## Roadmap

### Completed

- [x] Model auto-tuning by LOC
- [x] One-click documentation fixes
- [x] React dashboard
- [x] Audit tree, export panel, and Discord panel
- [x] Rich TUI and shell completion
- [x] Profiles and global config layering
- [x] Discord slash-command bot
- [x] SARIF output for IDE integration
- [x] **Composite GitHub Action (v2.1)** - 10x faster!
- [x] **7B default model + SKIP status (v2.2)** - near-zero false positives

### Planned

- [ ] VS Code extension
- [ ] Pre-commit hook package (npm/pip)
- [ ] Multi-model voting and consensus
- [ ] JavaScript/TypeScript support
- [ ] Publish to GitHub Marketplace
- [x] pip install from PyPI / GitHub

---

## Contributing

Contributions are welcome!

### Development Setup

```bash
git clone https://github.com/srivatsa-source/dockdesk.git
cd dockdesk
python -m venv .venv
source .venv/bin/activate  # or .venv\Scripts\activate on Windows
pip install -e .           # Editable install
```

### Project Structure

```
dockdesk/
├── action.yml            # GitHub Composite Action
├── pyproject.toml        # Package metadata & dependencies
├── dockdesk/             # Core Python package
│   ├── cli.py            # CLI entry point (dockdesk command)
│   ├── graph.py          # LangGraph audit pipeline
│   ├── discovery.py      # File discovery
│   ├── rag.py            # RAG retrieval
│   ├── fixer.py          # Fix generation
│   ├── models.py         # Model selection & validation
│   ├── nodes.py          # LangGraph nodes
│   └── ...
├── dashboard/            # React visualization app
└── tests/                # Test suite & manifests
```

---


## Advanced / Legacy Commands
DockDesk contains several legacy features (TUI, React Dashboard, Discord Bot, Profiles, and advanced model management) which are now hidden by default to keep the CLI minimal. You can access these commands by passing the `--legacy` flag:
```bash
dockdesk --legacy dashboard --open
dockdesk --legacy discord-bot
dockdesk --legacy tui
```

## License

MIT License - see [LICENSE](LICENSE) for details.

---

**DockDesk** - Industry-grade semantic auditing for high-value repositories.
