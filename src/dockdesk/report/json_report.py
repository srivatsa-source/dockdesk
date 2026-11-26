"""JSON reporter for DockDesk findings."""

from __future__ import annotations

import json
from typing import Any

from dockdesk import __version__
from dockdesk.models import Finding


def format_json(
    findings: list[Finding],
    doc_count: int,
    total_claims: int,
    elapsed_seconds: float,
    suppressed_baseline: int = 0,
) -> str:
    """Serialize findings and summary metadata to formatted JSON."""
    payload: dict[str, Any] = {
        "version": __version__,
        "summary": {
            "errors": sum(1 for f in findings if f.severity == "error"),
            "warnings": sum(1 for f in findings if f.severity == "warning"),
            "doc_files": doc_count,
            "total_claims": total_claims,
            "suppressed_baseline": suppressed_baseline,
            "elapsed_seconds": round(elapsed_seconds, 4),
        },
        "findings": [
            {
                "id": f.claim.id,
                "kind": f.claim.kind,
                "status": f.status,
                "severity": f.severity,
                "doc_path": f.claim.doc_path,
                "line_start": f.claim.line_start,
                "line_end": f.claim.line_end,
                "raw_text": f.claim.raw_text,
                "normalized": f.claim.normalized,
                "message": f.message,
                "evidence": [{"file": ev_file, "line": ev_line} for ev_file, ev_line in f.evidence],
                "suggestion": (
                    {
                        "file": f.suggestion.file,
                        "line_start": f.suggestion.line_start,
                        "line_end": f.suggestion.line_end,
                        "old_text": f.suggestion.old_text,
                        "new_text": f.suggestion.new_text,
                        "description": f.suggestion.description,
                    }
                    if f.suggestion
                    else None
                ),
            }
            for f in findings
        ],
    }
    return json.dumps(payload, indent=2)
