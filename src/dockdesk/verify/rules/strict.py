"""Strict-mode rule: warn on undocumented CLI flags and env vars defined in code."""

from __future__ import annotations

from dockdesk.discovery import Discovery
from dockdesk.extract.claims import Claim
from dockdesk.extract.markdown import CLI_FLAG_RE, COMMON_NON_PROJECT_ENV_VARS
from dockdesk.facts.index import FactIndex
from dockdesk.facts.treesitter import is_non_product_path
from dockdesk.models import Fact, Finding

_STANDARD_ENV_PREFIXES = (
    "GITHUB_", "RUNNER_", "CI_", "VERCEL_", "NPM_", "UV_", "PIP_",
    "CARGO_", "RUSTUP_", "PYTEST_", "JEST_", "VITEST_", "LC_", "XDG_",
)


def _first_product_fact(facts: list[Fact]) -> Fact | None:
    for fact in facts:
        if not is_non_product_path(fact.file):
            return fact
    return None


def _collect_prose_flags(index: FactIndex) -> set[str]:
    flags: set[str] = set()
    try:
        doc_files = Discovery(index.root, respect_gitignore=True).discover().doc_files
    except OSError:
        return flags
    for path in doc_files:
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for m in CLI_FLAG_RE.finditer(text):
            flags.add(m.group(1))
    return flags


def find_undocumented_facts(
    claims: list[Claim],
    index: FactIndex,
    env_ignore: set[str],
) -> list[Finding]:
    """Return warning Findings for code-defined CLI flags and env vars absent from docs."""
    documented_flags = {c.normalized for c in claims if c.kind == "cli_flag"}
    documented_flags |= _collect_prose_flags(index)
    documented_envs = {c.normalized for c in claims if c.kind == "env_var"}
    findings: list[Finding] = []

    for flag, facts in sorted(index.cli_flags.items()):
        if flag in ("--help", "--version") or flag in documented_flags:
            continue
        f0 = _first_product_fact(facts)
        if f0 is None:
            continue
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
        if (
            env_name in env_ignore
            or env_name in documented_envs
            or env_name in COMMON_NON_PROJECT_ENV_VARS
            or len(env_name) <= 3
            or env_name.startswith(_STANDARD_ENV_PREFIXES)
        ):
            continue
        f0 = _first_product_fact(facts)
        if f0 is None:
            continue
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
