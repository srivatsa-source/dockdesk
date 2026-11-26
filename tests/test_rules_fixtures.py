"""Fixture-repo tests for all 7 Phase 1 rules (positive, negative, and near-miss cases)."""

from __future__ import annotations

import subprocess
from pathlib import Path

from dockdesk.config import DockDeskConfig
from dockdesk.discovery import Discovery
from dockdesk.extract.claims import Claim
from dockdesk.extract.markdown import extract_claims_from_file
from dockdesk.facts.index import FactIndex
from dockdesk.verify.engine import VerifyResult, verify_claims


def _run_repo(
    root: Path, config: DockDeskConfig | None = None, strict: bool = False
) -> VerifyResult:
    cfg = config or DockDeskConfig()
    disc = Discovery(root, respect_gitignore=cfg.respect_gitignore).discover()
    idx = FactIndex.build(root, disc.code_files, extra_cli_names=cfg.cli_names)
    claims: list[Claim] = []
    for doc in disc.doc_files:
        claims.extend(extract_claims_from_file(doc, root, cli_names=idx.cli_names))
    return verify_claims(claims, idx, config=cfg, strict=strict)


def test_rule_file_path_fixture(tmp_path: Path) -> None:
    (tmp_path / "src" / "core").mkdir(parents=True)
    (tmp_path / "src" / "core" / "utils.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "demo"\n', encoding="utf-8")
    (tmp_path / "README.md").write_text(
        "# Demo\n\n"
        "Valid: `src/core/utils.py`, `utils.py`, `src/core/`, `pyproject.toml`.\n"
        "Near-miss placeholders: `<path/to/file.py>`, `dist/demo.whl`, "
        "`application/json`, `true/false`.\n"
        "Broken: `src/missing_util.py` and `src/core/utlis.py`.\n",
        encoding="utf-8",
    )

    res = _run_repo(tmp_path)
    broken = [f for f in res.findings if f.claim.kind == "file_path"]
    norms = {f.claim.normalized for f in broken}
    assert norms == {"src/missing_util.py", "src/core/utlis.py"}
    close = next(f for f in broken if f.claim.normalized == "src/core/utlis.py")
    assert close.suggestion is not None
    assert close.suggestion.new_text == "src/core/utils.py"


def test_rule_file_path_git_rename_suggestion(tmp_path: Path) -> None:
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Tester"], cwd=tmp_path, check=True)

    (tmp_path / "src").mkdir()
    old = tmp_path / "src" / "old_mod.py"
    old.write_text("def hello():\n    return 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)

    (tmp_path / "src" / "core").mkdir()
    new = tmp_path / "src" / "core" / "new_mod.py"
    subprocess.run(["git", "mv", str(old), str(new)], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-m", "rename"], cwd=tmp_path, check=True, capture_output=True)

    (tmp_path / "README.md").write_text("See `src/old_mod.py`.\n", encoding="utf-8")
    res = _run_repo(tmp_path)
    assert len(res.findings) == 1
    assert res.findings[0].suggestion is not None
    assert res.findings[0].suggestion.new_text == "src/core/new_mod.py"


def test_rule_link_fixture(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "guide.md").write_text("# Guide\n\n## Setup Steps\n", encoding="utf-8")
    (tmp_path / "README.md").write_text(
        "# Home\n\n"
        "## Install\n\n"
        "[Valid section](#install)\n"
        "[Valid file](docs/guide.md#setup-steps)\n"
        "[External near-miss](https://example.com/nope#missing)\n"
        "[Broken anchor](docs/guide.md#setup-step)\n"
        "[Broken file](docs/missing.md)\n",
        encoding="utf-8",
    )

    res = _run_repo(tmp_path)
    broken = [(f.claim.normalized, f.message) for f in res.findings if f.claim.kind == "link"]
    assert len(broken) == 2
    assert any("docs/guide.md#setup-step" in norm for norm, _ in broken)
    assert any("docs/missing.md" in norm for norm, _ in broken)


def test_rule_cli_command_fixture(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text(
        '{"name": "webapp", "scripts": {"build": "vite build", "test": "vitest"}}\n',
        encoding="utf-8",
    )
    (tmp_path / "Makefile").write_text("lint:\n\truff check .\n", encoding="utf-8")
    (tmp_path / "justfile").write_text("fmt:\n\truff format .\n", encoding="utf-8")
    (tmp_path / "docker-compose.yml").write_text(
        "services:\n  api:\n    image: python:3.12\n", encoding="utf-8"
    )
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "webapp"\n[tool.poe.tasks]\ndev = "uvicorn app:app"\n',
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text(
        "# Commands\n\n"
        "```bash\n"
        "npm install\n"
        "npm run build\n"
        "make lint\n"
        "just fmt\n"
        "poe dev\n"
        "docker compose up api\n"
        "npm run build:prod\n"
        "make deploy\n"
        "just clean\n"
        "poe missing\n"
        "docker compose up worker\n"
        "```\n",
        encoding="utf-8",
    )

    res = _run_repo(tmp_path)
    broken = {f.claim.normalized for f in res.findings if f.claim.kind == "cli_command"}
    assert broken == {
        "npm run build:prod",
        "make deploy",
        "just clean",
        "poe missing",
        "docker compose up worker",
    }


def test_rule_cli_flag_fixture(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "mytool"\n[project.scripts]\nmytool = "mytool.cli:main"\n',
        encoding="utf-8",
    )
    (tmp_path / "cli.py").write_text(
        "import click\n\n"
        "@click.command()\n"
        "@click.option('--fast', is_flag=True)\n"
        "@click.option('--verbose/--no-verbose', default=False)\n"
        "def main(fast, verbose):\n"
        "    pass\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text(
        "# CLI\n\n"
        "```bash\n"
        "pip install --upgrade mytool\n"
        "mytool --help\n"
        "mytool --fast --no-verbose\n"
        "mytool --turbo\n"
        "```\n",
        encoding="utf-8",
    )

    res = _run_repo(tmp_path)
    broken = [f for f in res.findings if f.claim.kind == "cli_flag"]
    assert [f.claim.normalized for f in broken] == ["--turbo"]
    assert broken[0].evidence == [("cli.py", 4)] or broken[0].evidence[0][0] == "cli.py"


def test_rule_env_var_fixture(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text(
        "import os\n\n"
        "KEY = os.getenv('OPENAI_API_KEY')\n"
        "PORT = os.environ['APP_PORT']\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text(
        "# Env\n\n"
        "Set `OPENAI_API_KEY`, `APP_PORT`, and `PATH` in your shell.\n"
        "Broken close-match: `API_KEY`.\n\n"
        "```dotenv\n"
        "OPENAI_API_KEY=sk-123\n"
        "DEAD_VAR=true\n"
        "```\n\n"
        "# Constants\n\n"
        "Near-miss prose constant: `HTTP_OK` and `SOME_RANDOM_CONST`.\n",
        encoding="utf-8",
    )

    res = _run_repo(tmp_path)
    broken = {f.claim.normalized: f for f in res.findings if f.claim.kind == "env_var"}
    assert set(broken.keys()) == {"API_KEY", "DEAD_VAR"}
    assert broken["API_KEY"].suggestion is not None
    assert broken["API_KEY"].suggestion.new_text == "OPENAI_API_KEY"


def test_rule_version_fixture(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nrequires-python = ">=3.11"\n',
        encoding="utf-8",
    )
    (tmp_path / "package.json").write_text(
        '{"name": "demo", "engines": {"node": ">=20"}}\n',
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text(
        "# Requirements\n\n"
        "Near-miss prose: added in Python 3.12.\n"
        "Compatible: Requires Python 3.11+.\n"
        "Broken Python: Requires Python 3.8+.\n"
        "Broken Node: Requires Node 18+.\n",
        encoding="utf-8",
    )

    res = _run_repo(tmp_path)
    broken = {f.claim.normalized for f in res.findings if f.claim.kind == "version"}
    assert broken == {"python:>=3.8", "node:>=18"}


def test_rule_config_key_fixture(tmp_path: Path) -> None:
    (tmp_path / "config.py").write_text(
        "from dataclasses import dataclass\n\n"
        "@dataclass\n"
        "class AppConfig:\n"
        "    timeout: int = 30\n"
        "    retries: int = 3\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text(
        "# Config\n\n"
        "GitHub Actions near-miss:\n\n"
        "```yaml\n"
        "on: [push]\n"
        "jobs:\n"
        "  test:\n"
        "    runs-on: ubuntu-latest\n"
        "```\n\n"
        "Project config (`dockdesk.toml`):\n\n"
        "```toml\n"
        "timeout = 10\n"
        "retires = 2\n"
        "```\n",
        encoding="utf-8",
    )

    res = _run_repo(tmp_path)
    broken = [f for f in res.findings if f.claim.kind == "config_key"]
    assert [f.claim.normalized for f in broken] == ["retires"]
    assert broken[0].suggestion is not None
    assert broken[0].suggestion.new_text == "retries"


def test_edge_cases_links_subcommands_and_missing_manifests(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "README.md").write_text("# Docs Index\n\n## Details\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "tool"\n[project.scripts]\ntool = "tool:main"\n',
        encoding="utf-8",
    )
    (tmp_path / "tool.py").write_text(
        "import click\n"
        "@click.group()\n"
        "def main(): pass\n"
        "@main.command()\n"
        "def sync(): pass\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text(
        "# Tool\n\n"
        "[Dir anchor](docs/#details)\n"
        "[Bad dir anchor](docs/#detail)\n"
        "`npm run x`\n"
        "`make build`\n"
        "`just fmt`\n"
        "`poe check`\n"
        "`docker compose up api`\n"
        "`tool sync`\n"
        "`tool bogus`\n"
        "Requires Go 1.22+.\n",
        encoding="utf-8",
    )

    res = _run_repo(tmp_path)
    broken_norms = {(f.claim.kind, f.claim.normalized) for f in res.findings}
    assert ("link", "docs/#detail") in broken_norms
    assert ("cli_command", "tool bogus") in broken_norms
    assert ("link", "docs/#details") not in broken_norms
    assert ("cli_command", "tool sync") not in broken_norms
    assert ("cli_command", "npm run x") not in broken_norms


def test_link_git_rename_and_dir_without_readme(tmp_path: Path) -> None:
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Tester"], cwd=tmp_path, check=True)

    docs = tmp_path / "docs"
    docs.mkdir()
    old_doc = docs / "old_guide.md"
    old_doc.write_text("# Old\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)

    new_doc = docs / "new_guide.md"
    subprocess.run(["git", "mv", str(old_doc), str(new_doc)], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-m", "rename"], cwd=tmp_path, check=True, capture_output=True)

    empty_dir = tmp_path / "empty_dir"
    empty_dir.mkdir()
    (tmp_path / "README.md").write_text(
        "[Renamed](docs/old_guide.md)\n"
        "[Fuzzy](docs/new_guid.md)\n"
        "[Dir](empty_dir/#sec)\n",
        encoding="utf-8",
    )

    res = _run_repo(tmp_path)
    by_norm = {f.claim.normalized: f for f in res.findings}
    assert by_norm["docs/old_guide.md"].suggestion is not None
    assert by_norm["docs/old_guide.md"].suggestion.new_text == "docs/new_guide.md"
    assert by_norm["docs/new_guid.md"].suggestion is not None
    assert by_norm["docs/new_guid.md"].suggestion.new_text == "docs/new_guide.md"
    assert "empty_dir/#sec" not in by_norm
