"""Thin CLI entry point for DockDesk."""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Any, Optional

import click

from dockdesk import __version__
from dockdesk.baseline import filter_baselined, load_baseline, save_baseline
from dockdesk.config import DockDeskConfig, load_config
from dockdesk.discovery import Discovery
from dockdesk.extract.claims import Claim
from dockdesk.extract.markdown import extract_claims_from_file
from dockdesk.facts.index import FactIndex
from dockdesk.models import FailOn, Finding
from dockdesk.report.json_report import format_json
from dockdesk.report.sarif import format_sarif
from dockdesk.report.terminal import print_terminal
from dockdesk.verify.engine import VerifyResult, verify_claims


class DefaultCheckGroup(click.Group):
    """Click group that defaults to `check` when no subcommand is given."""

    def parse_args(self, ctx: click.Context, args: list[str]) -> list[str]:
        if not args:
            args = ["check"]
        elif args[0] not in self.commands and args[0] not in ("-h", "--help", "--version"):
            args = ["check", *args]
        return super().parse_args(ctx, args)


def _find_repo_root(start: Path) -> Path:
    cur = start.resolve()
    if cur.is_file():
        cur = cur.parent
    for cand in (cur, *cur.parents):
        if (
            (cand / ".git").exists()
            or (cand / "pyproject.toml").is_file()
            or (cand / "package.json").is_file()
        ):
            return cand
    return cur


def _run_check_pipeline(
    paths: tuple[str, ...],
    workspace: Optional[str],
    config_path: Optional[str],
    strict: Optional[bool],
    no_ignore: bool,
) -> tuple[Path, DockDeskConfig, list[Path], VerifyResult, float]:
    t0 = time.perf_counter()

    if workspace:
        root = Path(workspace).resolve()
    elif paths:
        root = _find_repo_root(Path(paths[0]))
    else:
        root = Path(".").resolve()

    if not root.is_dir():
        raise click.ClickException(f"Workspace does not exist: {root}")

    cfg_file = Path(config_path).resolve() if config_path else None
    if cfg_file is not None and not cfg_file.is_file():
        raise click.ClickException(f"Config file not found: {cfg_file}")

    cfg = load_config(root, cfg_file)
    respect_gitignore = False if no_ignore else cfg.respect_gitignore

    discovered = Discovery(
        root_dir=root,
        include_patterns=cfg.include or None,
        exclude_patterns=cfg.exclude or None,
        respect_gitignore=respect_gitignore,
    ).discover()

    doc_files = discovered.doc_files
    if paths:
        selected: list[Path] = []
        resolved_targets = [Path(p).resolve() for p in paths]
        for target in resolved_targets:
            if not target.exists():
                raise click.ClickException(f"Path not found: {target}")
            if target.is_file():
                if target not in selected:
                    selected.append(target)
            elif target.is_dir():
                for df in doc_files:
                    if (df == target or target in df.parents) and df not in selected:
                        selected.append(df)
        doc_files = sorted(selected)

    index = FactIndex.build(root, discovered.code_files, extra_cli_names=cfg.cli_names)

    claims: list[Claim] = []
    for doc in doc_files:
        claims.extend(extract_claims_from_file(doc, root, cli_names=index.cli_names))

    result = verify_claims(claims, index, config=cfg, strict=strict)
    elapsed = time.perf_counter() - t0
    return root, cfg, doc_files, result, elapsed


def _should_fail(findings: list[Finding], fail_on: FailOn) -> bool:
    if fail_on == "never":
        return False
    if fail_on == "warning":
        return any(f.severity in ("error", "warning") for f in findings)
    return any(f.severity == "error" for f in findings)


@click.group(cls=DefaultCheckGroup, context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(version=__version__, prog_name="dockdesk")
def main() -> None:
    """DockDesk: a deterministic linter for claims in docs and agent files."""


@main.command()
@click.argument("paths", nargs=-1, type=click.Path())
@click.option(
    "--format",
    "output_format",
    type=click.Choice(["terminal", "json", "sarif"], case_sensitive=False),
    default="terminal",
    show_default=True,
    help="Output format.",
)
@click.option(
    "--strict",
    is_flag=True,
    default=False,
    help="Warn on undocumented flags and env vars.",
)
@click.option(
    "--fail-on",
    type=click.Choice(["error", "warning", "never"], case_sensitive=False),
    default=None,
    help="Severity threshold that triggers exit code 1 (default: error).",
)
@click.option(
    "--config",
    "config_path",
    type=click.Path(),
    default=None,
    help="Path to dockdesk.toml.",
)
@click.option(
    "--workspace",
    "-C",
    type=click.Path(),
    default=None,
    help="Repository root directory.",
)
@click.option("--no-ignore", is_flag=True, default=False, help="Do not apply .gitignore rules.")
@click.option(
    "--no-baseline",
    is_flag=True,
    default=False,
    help="Ignore .dockdesk-baseline.json.",
)
def check(
    paths: tuple[str, ...],
    output_format: str,
    strict: bool,
    fail_on: Optional[str],
    config_path: Optional[str],
    workspace: Optional[str],
    no_ignore: bool,
    no_baseline: bool,
) -> None:
    """Check documentation and agent instruction claims against code."""
    try:
        root, cfg, doc_files, result, elapsed = _run_check_pipeline(
            paths=paths,
            workspace=workspace,
            config_path=config_path,
            strict=True if strict else None,
            no_ignore=no_ignore,
        )
    except click.ClickException as exc:
        click.echo(f"error: {exc.message}", err=True)
        sys.exit(2)
    except Exception as exc:  # pragma: no cover - defensive tool error exit
        click.echo(f"tool error: {exc}", err=True)
        sys.exit(2)

    findings = result.findings
    suppressed = 0
    if not no_baseline:
        baseline_ids = load_baseline(root / cfg.baseline_file)
        if baseline_ids:
            filtered = filter_baselined(findings, baseline_ids)
            suppressed = len(findings) - len(filtered)
            findings = filtered

    fmt = output_format.lower()
    if fmt == "json":
        click.echo(
            format_json(
                findings,
                doc_count=len(doc_files),
                total_claims=result.total_claims,
                elapsed_seconds=elapsed,
                suppressed_baseline=suppressed,
            )
        )
    elif fmt == "sarif":
        click.echo(format_sarif(findings))
    else:
        print_terminal(
            findings,
            doc_count=len(doc_files),
            elapsed_seconds=elapsed,
            suppressed_baseline=suppressed,
        )

    effective_fail_on: Any = fail_on.lower() if fail_on else cfg.fail_on
    sys.exit(1 if _should_fail(findings, effective_fail_on) else 0)


@main.command()
@click.argument("paths", nargs=-1, type=click.Path())
@click.option(
    "--workspace",
    "-C",
    type=click.Path(),
    default=None,
    help="Repository root directory.",
)
@click.option(
    "--config",
    "config_path",
    type=click.Path(),
    default=None,
    help="Path to dockdesk.toml.",
)
@click.option(
    "--strict",
    is_flag=True,
    default=False,
    help="Include strict warnings in baseline.",
)
def baseline(
    paths: tuple[str, ...],
    workspace: Optional[str],
    config_path: Optional[str],
    strict: bool,
) -> None:
    """Snapshot current findings into `.dockdesk-baseline.json`."""
    try:
        root, cfg, _, result, _ = _run_check_pipeline(
            paths=paths,
            workspace=workspace,
            config_path=config_path,
            strict=True if strict else None,
            no_ignore=False,
        )
        bpath = root / cfg.baseline_file
        count = save_baseline(bpath, result.findings)
        click.echo(f"Wrote {count} finding(s) to {bpath.relative_to(root).as_posix()}")
    except click.ClickException as exc:
        click.echo(f"error: {exc.message}", err=True)
        sys.exit(2)
    except Exception as exc:  # pragma: no cover
        click.echo(f"tool error: {exc}", err=True)
        sys.exit(2)
