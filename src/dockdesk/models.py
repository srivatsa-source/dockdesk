"""Core data models for DockDesk facts, findings, and edit suggestions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Optional

from dockdesk.extract.claims import Claim

FindingStatus = Literal["VERIFIED", "BROKEN", "UNVERIFIABLE"]
Severity = Literal["error", "warning", "info"]
FailOn = Literal["error", "warning", "never"]


@dataclass(frozen=True)
class Fact:
    """A single verifiable fact extracted from code or project manifests."""

    kind: str
    name: str
    value: str
    file: str
    line: int
    content_hash: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class EditSuggestion:
    """A deterministic suggested edit for a finding."""

    file: str
    line_start: int
    line_end: int
    old_text: str
    new_text: str
    description: str


@dataclass(frozen=True)
class Finding:
    """Verification outcome for a single documentation claim."""

    claim: Claim
    status: FindingStatus
    severity: Severity
    message: str
    evidence: list[tuple[str, int]] = field(default_factory=list)
    suggestion: Optional[EditSuggestion] = None
    condition: str = ""
