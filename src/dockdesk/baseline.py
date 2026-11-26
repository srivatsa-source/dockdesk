"""Baseline snapshot management (`.dockdesk-baseline.json`)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from dockdesk.models import Finding


def load_baseline(baseline_path: Path) -> set[str]:
    """Load baselined claim IDs from `.dockdesk-baseline.json`."""
    if not baseline_path.is_file():
        return set()
    try:
        data: Any = json.loads(baseline_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return set()
    if not isinstance(data, dict):
        return set()
    entries = data.get("entries", [])
    if not isinstance(entries, list):
        return set()
    return {str(e["id"]) for e in entries if isinstance(e, dict) and "id" in e}


def save_baseline(baseline_path: Path, findings: list[Finding]) -> int:
    """Write current findings as a deterministic baseline snapshot."""
    entries = [
        {
            "id": f.claim.id,
            "kind": f.claim.kind,
            "doc_path": f.claim.doc_path,
            "line_start": f.claim.line_start,
            "normalized": f.claim.normalized,
            "message": f.message,
        }
        for f in findings
    ]
    payload = {"version": 1, "entries": entries}
    baseline_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return len(entries)


def filter_baselined(findings: list[Finding], baseline_ids: set[str]) -> list[Finding]:
    """Filter out findings whose claim ID is already present in the baseline."""
    if not baseline_ids:
        return findings
    return [f for f in findings if f.claim.id not in baseline_ids]
