"""Claim dataclass and deterministic claim ID generation."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class ClaimKind(str, Enum):
    """Supported claim kinds in DockDesk v4."""

    CLI_COMMAND = "cli_command"
    CLI_FLAG = "cli_flag"
    ENV_VAR = "env_var"
    FILE_PATH = "file_path"
    LINK = "link"
    VERSION = "version"
    CONFIG_KEY = "config_key"


def make_claim_id(kind: str, normalized: str, doc_path: str) -> str:
    """Build a stable, deterministic 16-char hex ID from kind + normalized + doc_path."""
    payload = f"{kind}\x00{normalized}\x00{doc_path}".encode()
    return hashlib.sha256(payload).hexdigest()[:16]


@dataclass(frozen=True)
class Claim:
    """A concrete claim extracted from a documentation or agent instruction file."""

    id: str
    kind: str
    doc_path: str
    line_start: int
    line_end: int
    raw_text: str
    normalized: str
    confidence: float
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        kind: str,
        doc_path: str,
        line_start: int,
        line_end: int,
        raw_text: str,
        normalized: str,
        confidence: float = 1.0,
        metadata: dict[str, Any] | None = None,
    ) -> Claim:
        """Create a Claim with its deterministic ID computed automatically."""
        return cls(
            id=make_claim_id(kind, normalized, doc_path),
            kind=kind,
            doc_path=doc_path,
            line_start=line_start,
            line_end=line_end,
            raw_text=raw_text,
            normalized=normalized,
            confidence=confidence,
            metadata=metadata or {},
        )
