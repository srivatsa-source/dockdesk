"""Post-gate remediation regression tests (steps 1-4)."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from click.testing import CliRunner

from dockdesk.cli import main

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
