"""Thin CLI entry point for DockDesk."""

from __future__ import annotations

import click

from dockdesk import __version__


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(version=__version__, prog_name="dockdesk")
def main() -> None:
    """DockDesk: a deterministic linter for claims in docs and agent files."""


@main.command()
@click.argument("paths", nargs=-1, type=click.Path(exists=True))
def check(paths: tuple[str, ...]) -> None:
    """Check documentation and agent instruction claims against code."""
    target = list(paths) or ["."]
    click.echo(f"dockdesk v{__version__}: check engine comes in Phase 1 (paths={target}).")
