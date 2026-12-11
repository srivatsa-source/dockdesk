"""Confidence tiers: measured severity per rule condition.

Policy (Stage 10 spec): a condition may be reported as ``error`` only when its
measured precision on labeled data that was **not** used for tuning is at least
90%. Every other condition, including unmeasured ones, is reported as
``warning``. Full-repo audit output is therefore advisory until a fresh
held-out run promotes a condition.

Measured non-tuning data is the Stage 10 round-2 untuned run
(``eval/heldout2_findings.csv``), captured before any rule fix:

    condition         TP   FP   n   precision
    broken_anchor      7    1   8     87.5%
    broken_link        2   15  17     11.8%
    cli_command        1    2   3     33.3%
    env_var            0    2   2      0.0%
    file_path          0    1   1      0.0%
    version            3    3   6     50.0%
    cli_flag           -    -   -   unmeasured
    config_key         -    -   -   unmeasured
    lockfile_mismatch  -    -   -   unmeasured

No condition reaches 90%, so every condition maps to ``warning`` today. The
table stays explicit so promotion is a one-line, evidence-backed change.
"""

from __future__ import annotations

from dataclasses import replace

from dockdesk.models import Finding, Severity

# (claim kind, condition) -> measured tier. Only >= 90% non-tuning precision
# belongs here as "error".
TIER_TABLE: dict[tuple[str, str], Severity] = {
    ("link", "broken_anchor"): "warning",
    ("link", "broken_link"): "warning",
    ("cli_command", "unknown_command"): "warning",
    ("env_var", "unknown_env_var"): "warning",
    ("file_path", "moved_path"): "warning",
    ("file_path", "missing_path"): "warning",
    ("version", "version_mismatch"): "warning",
    ("cli_flag", "unknown_flag"): "warning",
    ("config_key", "unknown_config_key"): "warning",
    ("cli_command", "lockfile_mismatch"): "warning",
}

# Measured precision backing the table, kept next to it so docs and tests agree.
CONDITION_PRECISION: dict[tuple[str, str], tuple[int, int]] = {
    ("link", "broken_anchor"): (7, 8),
    ("link", "broken_link"): (2, 17),
    ("cli_command", "unknown_command"): (1, 3),
    ("env_var", "unknown_env_var"): (0, 2),
    ("file_path", "missing_path"): (0, 1),
    ("version", "version_mismatch"): (3, 6),
}

DEFAULT_SEVERITY: Severity = "warning"
PROMOTION_THRESHOLD = 0.90


def tier_for(kind: str, condition: str) -> Severity:
    """Return the reporting severity for a BROKEN finding condition."""
    return TIER_TABLE.get((kind, condition), DEFAULT_SEVERITY)


def apply_tier(finding: Finding) -> Finding:
    """Apply the confidence tier to a BROKEN finding; leave others untouched."""
    if finding.status != "BROKEN":
        return finding
    severity = tier_for(finding.claim.kind, finding.condition)
    if severity == finding.severity:
        return finding
    return replace(finding, severity=severity)
