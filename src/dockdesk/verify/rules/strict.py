"""Strict-mode rule: warn on undocumented CLI flags and env vars defined in code."""

from __future__ import annotations

from dockdesk.extract.claims import Claim
from dockdesk.facts.index import FactIndex
from dockdesk.models import Finding


def find_undocumented_facts(
    claims: list[Claim],
    index: FactIndex,
    env_ignore: set[str],
) -> list[Finding]:
    """Return warning Findings for code-defined CLI flags and env vars absent from docs."""
    documented_flags = {c.normalized for c in claims if c.kind == "cli_flag"}
    documented_envs = {c.normalized for c in claims if c.kind == "env_var"}
    findings: list[Finding] = []

    for flag, facts in sorted(index.cli_flags.items()):
        if flag in ("--help", "--version") or flag in documented_flags:
            continue
        f0 = facts[0]
        synthetic = Claim.create(
            kind="cli_flag",
            doc_path=f0.file,
            line_start=f0.line,
            line_end=f0.line,
            raw_text=flag,
            normalized=flag,
        )
        findings.append(
            Finding(
                claim=synthetic,
                status="BROKEN",
                severity="warning",
                message=f"undocumented CLI flag {flag} defined at {f0.file}:{f0.line}",
                evidence=[(f0.file, f0.line)],
            )
        )

    for env_name, facts in sorted(index.env_vars.items()):
        if env_name in env_ignore or env_name in documented_envs:
            continue
        f0 = facts[0]
        synthetic = Claim.create(
            kind="env_var",
            doc_path=f0.file,
            line_start=f0.line,
            line_end=f0.line,
            raw_text=env_name,
            normalized=env_name,
        )
        findings.append(
            Finding(
                claim=synthetic,
                status="BROKEN",
                severity="warning",
                message=f"undocumented env var {env_name} read at {f0.file}:{f0.line}",
                evidence=[(f0.file, f0.line)],
            )
        )

    return findings
