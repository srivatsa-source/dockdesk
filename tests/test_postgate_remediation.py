"""Post-gate remediation regression tests (steps 1-4)."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from click.testing import CliRunner

from dockdesk.cli import main
from dockdesk.config import DockDeskConfig
from dockdesk.discovery import Discovery
from dockdesk.extract.claims import Claim
from dockdesk.extract.markdown import extract_claims_from_file
from dockdesk.facts.index import FactIndex
from dockdesk.verify.engine import VerifyResult, verify_claims

ROOT = Path(__file__).resolve().parents[1]


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        env=dict(os.environ),
        check=True,
        capture_output=True,
        text=True,
    )


def _init_git_repo(root: Path) -> None:
    _git(root, "init")
    _git(root, "config", "user.email", "test@example.com")
    _git(root, "config", "user.name", "Tester")


def _run_repo(root: Path) -> VerifyResult:
    cfg = DockDeskConfig()
    disc = Discovery(root, respect_gitignore=cfg.respect_gitignore).discover()
    idx = FactIndex.build(root, disc.code_files, extra_cli_names=cfg.cli_names)
    claims: list[Claim] = []
    for doc in disc.doc_files:
        claims.extend(extract_claims_from_file(doc, root, cli_names=idx.cli_names))
    return verify_claims(claims, idx, config=cfg)


def test_action_and_precommit_default_fail_on_never() -> None:
    action = (ROOT / "action.yml").read_text(encoding="utf-8")
    hook = (ROOT / ".pre-commit-hooks.yaml").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")

    assert "default: 'never'" in action
    assert "FAIL_ON=never" in action
    assert "FAIL_ON=warning" not in action
    assert "FAIL_ON=error" not in action
    assert "entry: dockdesk check --staged --fail-on never" in hook
    assert "working gate" not in readme
    assert "--fail-on never" in readme


def test_cli_since_and_staged_are_advisory_by_default(tmp_path: Path) -> None:
    _init_git_repo(tmp_path)
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n[project.scripts]\ndemo = "cli:main"\n',
        encoding="utf-8",
    )
    (tmp_path / "cli.py").write_text(
        "import click\n@click.command()\n@click.option('--fast', is_flag=True)\n"
        "def main(fast): pass\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text("Run `demo --fast`.\n", encoding="utf-8")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "initial")
    (tmp_path / "cli.py").write_text(
        "import click\n@click.command()\n@click.option('--quick', is_flag=True)\n"
        "def main(quick): pass\n",
        encoding="utf-8",
    )

    runner = CliRunner()
    since = runner.invoke(
        main, ["check", "-C", str(tmp_path), "--since", "HEAD", "--format", "json"]
    )
    assert since.exit_code == 0
    assert json.loads(since.output)["summary"]["warnings"] == 1

    _git(tmp_path, "add", "cli.py")
    staged = runner.invoke(
        main, ["check", "-C", str(tmp_path), "--staged", "--format", "json"]
    )
    assert staged.exit_code == 0
    assert json.loads(staged.output)["summary"]["warnings"] == 1


def test_version_requires_project_subject_near_miss_and_tp(tmp_path: Path) -> None:
    """TUNED near-miss fix: only project-subject version claims are verified."""
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nrequires-python = ">=3.10"\n',
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text(
        "Only if the target versions are all Python 3.5 or higher:\n"
        "Requires Python 3.9+.\n"
        "Supports Python 3.8+.\n",
        encoding="utf-8",
    )
    res = _run_repo(tmp_path)
    broken = [f.claim.normalized for f in res.findings if f.claim.kind == "version"]
    assert "python:>=3.5" not in broken
    assert "python:>=3.9" in broken
    assert "python:>=3.8" in broken
    non_project = [
        f
        for f in res.all_outcomes
        if f.claim.normalized == "python:>=3.5" and f.status == "UNVERIFIABLE"
    ]
    assert len(non_project) == 1
    assert "subject" in non_project[0].message


def test_cli_command_external_binary_and_migration_skip_near_miss_and_tp(
    tmp_path: Path,
) -> None:
    """TUNED near-miss fix: external runner binaries and migration docs are skipped."""
    (tmp_path / "package.json").write_text(
        '{"name": "app", "scripts": {"build": "vite build"}}\n',
        encoding="utf-8",
    )
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "guide.md").write_text(
        "Run `pnpm drizzle-kit generate`.\n\n## Migration from v1\n\nRun `npm run old-script`.\n",
        encoding="utf-8",
    )
    (tmp_path / "docs" / "migration-guide.md").write_text(
        "Run `npm run removed-script`.\n",
        encoding="utf-8",
    )
    (tmp_path / "docs" / "tutorial.md").write_text(
        "Run `npm run tutorial-missing`.\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text(
        "Run `npm run missing-script` and `pnpm drizzle-kit generate`.\n",
        encoding="utf-8",
    )
    res = _run_repo(tmp_path)
    broken = {(f.claim.kind, f.claim.normalized) for f in res.findings}
    assert broken == {("cli_command", "npm run missing-script")}
    external = [
        f
        for f in res.all_outcomes
        if f.claim.normalized == "pnpm drizzle-kit" and f.status == "UNVERIFIABLE"
    ]
    assert external


def test_env_var_symbol_permutation_suggestion_near_miss_and_tp(tmp_path: Path) -> None:
    """TUNED near-miss fix: token-set match beats edit distance for env vars."""
    (tmp_path / "app.py").write_text(
        "import os\nos.getenv('FORCE_COLOR')\nos.getenv('CLICOLOR_FORCE')\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text(
        "Respects the `CLIFORCE_COLOR` environment variable.\n",
        encoding="utf-8",
    )
    res = _run_repo(tmp_path)
    findings = [f for f in res.findings if f.claim.kind == "env_var"]
    assert [f.claim.normalized for f in findings] == ["CLIFORCE_COLOR"]
    assert findings[0].suggestion is not None
    assert findings[0].suggestion.new_text == "CLICOLOR_FORCE"


def test_cli_flag_token_permutation_suggestion_near_miss_and_tp(tmp_path: Path) -> None:
    """TUNED near-miss fix: token-set match beats edit distance for CLI flags."""
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n[project.scripts]\ndemo = "cli:main"\n',
        encoding="utf-8",
    )
    (tmp_path / "cli.py").write_text(
        "import click\n@click.command()\n@click.option('--color-force', is_flag=True)\n"
        "def main(color_force): pass\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text("Run `demo --force-color`.\n", encoding="utf-8")
    res = _run_repo(tmp_path)
    findings = [f for f in res.findings if f.claim.kind == "cli_flag"]
    assert [f.claim.normalized for f in findings] == ["--force-color"]
    assert findings[0].suggestion is not None
    assert findings[0].suggestion.new_text == "--color-force"
