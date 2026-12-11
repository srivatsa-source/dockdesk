"""Confidence tier tests: only measured >= 90% conditions may be errors."""

from __future__ import annotations

from dockdesk.extract.claims import Claim
from dockdesk.models import Finding
from dockdesk.verify.tiers import (
    CONDITION_PRECISION,
    DEFAULT_SEVERITY,
    PROMOTION_THRESHOLD,
    TIER_TABLE,
    apply_tier,
    tier_for,
)

MIN_PROMOTION_N = 20


def _broken(kind: str = "cli_flag", condition: str = "unknown_flag") -> Finding:
    claim = Claim.create(
        kind=kind,
        doc_path="README.md",
        line_start=1,
        line_end=1,
        raw_text="dockdesk --removed",
        normalized="--removed",
    )
    return Finding(
        claim=claim,
        status="BROKEN",
        severity="error",
        message="--removed not defined",
        condition=condition,
    )


def test_every_error_tier_has_measured_90_percent_precision() -> None:
    for key, severity in TIER_TABLE.items():
        if severity != "error":
            continue
        tp, n = CONDITION_PRECISION[key]
        assert n >= MIN_PROMOTION_N, f"{key} promoted with n={n} < {MIN_PROMOTION_N}"
        assert tp / n >= PROMOTION_THRESHOLD, f"{key} promoted at {tp}/{n}"


def test_unmeasured_conditions_default_to_warning() -> None:
    assert DEFAULT_SEVERITY == "warning"
    assert tier_for("cli_flag", "never_measured") == "warning"
    assert tier_for("config_key", "unknown_config_key") == "warning"


def test_broken_findings_are_demoted_to_warning() -> None:
    tiered = apply_tier(_broken())
    assert tiered.status == "BROKEN"
    assert tiered.severity == "warning"
    assert tiered.condition == "unknown_flag"


def test_verified_findings_keep_info_severity() -> None:
    claim = Claim.create(
        kind="link",
        doc_path="README.md",
        line_start=2,
        line_end=2,
        raw_text="[x](y.md)",
        normalized="y.md",
    )
    finding = Finding(
        claim=claim,
        status="VERIFIED",
        severity="info",
        message="link `y.md` is valid",
        condition="",
    )
    assert apply_tier(finding) is finding


def test_anchor_condition_stays_warning_below_threshold() -> None:
    # Round-3 untuned: 0/20 = 0.0%, below 90%.
    assert tier_for("link", "broken_anchor") == "warning"


def test_broken_link_stays_warning_below_threshold() -> None:
    # Round-3 untuned: 11/20 = 55.0%, below 90%.
    tp, n = CONDITION_PRECISION[("link", "broken_link")]
    assert n >= MIN_PROMOTION_N
    assert tp / n < PROMOTION_THRESHOLD
    assert tier_for("link", "broken_link") == "warning"
