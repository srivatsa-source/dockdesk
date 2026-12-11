"""Concise, scannable terminal reporter (no banners, no ASCII art)."""

from __future__ import annotations

from rich.console import Console

from dockdesk.models import Finding


def format_terminal(
    findings: list[Finding],
    doc_count: int,
    elapsed_seconds: float,
    suppressed_baseline: int = 0,
) -> str:
    """Format findings as one line per finding plus a one-line summary."""
    lines: list[str] = []
    for f in findings:
        loc = f"{f.claim.doc_path}:{f.claim.line_start}"
        lines.append(f"{loc}  {f.severity}  {f.claim.kind}  {f.message}")

    errors = sum(1 for f in findings if f.severity == "error")
    warnings = sum(1 for f in findings if f.severity == "warning")
    advisory = " (advisory)" if errors == 0 and warnings > 0 else ""
    baseline_note = f" ({suppressed_baseline} baselined)" if suppressed_baseline else ""
    summary = (
        f"{errors} error(s), {warnings} warning(s) across {doc_count} doc file(s)"
        f"{baseline_note} in {elapsed_seconds:.2f}s{advisory}"
    )
    lines.append(summary)
    return "\n".join(lines)


def print_terminal(
    findings: list[Finding],
    doc_count: int,
    elapsed_seconds: float,
    suppressed_baseline: int = 0,
    console: Console | None = None,
) -> None:
    """Print findings to the terminal without Rich markup surprises."""
    out = console or Console(highlight=False)
    for f in findings:
        loc = f"{f.claim.doc_path}:{f.claim.line_start}"
        color = "red" if f.severity == "error" else "yellow"
        out.print(
            f"[bold]{loc}[/bold]  [{color}]{f.severity}[/{color}]  "
            f"[cyan]{f.claim.kind}[/cyan]  {f.message}",
            markup=True,
            highlight=False,
        )
    errors = sum(1 for f in findings if f.severity == "error")
    warnings = sum(1 for f in findings if f.severity == "warning")
    advisory = " (advisory)" if errors == 0 and warnings > 0 else ""
    baseline_note = f" ({suppressed_baseline} baselined)" if suppressed_baseline else ""
    out.print(
        f"{errors} error(s), {warnings} warning(s) across {doc_count} doc file(s)"
        f"{baseline_note} in {elapsed_seconds:.2f}s{advisory}",
        highlight=False,
    )
