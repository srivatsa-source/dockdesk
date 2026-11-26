"""Smoke tests for the DockDesk CLI."""

from __future__ import annotations

from click.testing import CliRunner

from dockdesk import __version__
from dockdesk.cli import main


def test_version_option() -> None:
    runner = CliRunner()
    result = runner.invoke(main, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_help_option() -> None:
    runner = CliRunner()
    result = runner.invoke(main, ["--help"])
    assert result.exit_code == 0
    assert "check" in result.output
