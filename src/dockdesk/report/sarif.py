"""SARIF 2.1.0 reporter for GitHub Code Scanning and IDE integration."""

from __future__ import annotations

import json
from typing import Any

from dockdesk import __version__
from dockdesk.models import Finding

RULE_DESCRIPTIONS: dict[str, str] = {
    "file_path": "Documented file or directory path does not exist in the repository.",
    "link": "Relative markdown link or heading anchor target does not exist.",
    "cli_command": "Documented CLI command, script, or target is not defined.",
    "cli_flag": "Documented CLI flag is not defined by the CLI parser.",
    "env_var": "Documented environment variable is not read in source code.",
    "version": "Documented runtime version conflicts with project manifests.",
    "config_key": "Documented configuration key is not recognized by project config.",
}


def format_sarif(findings: list[Finding]) -> str:
    """Serialize findings into a SARIF 2.1.0 JSON string."""
    used_rules = sorted({f.claim.kind for f in findings})
    rules = [
        {
            "id": rule_id,
            "name": rule_id,
            "shortDescription": {
                "text": RULE_DESCRIPTIONS.get(rule_id, f"DockDesk {rule_id} check")
            },
        }
        for rule_id in used_rules
    ]

    results: list[dict[str, Any]] = []
    for f in findings:
        level = (
            "error"
            if f.severity == "error"
            else ("warning" if f.severity == "warning" else "note")
        )
        results.append(
            {
                "ruleId": f.claim.kind,
                "level": level,
                "message": {"text": f.message},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": f.claim.doc_path},
                            "region": {
                                "startLine": max(1, f.claim.line_start),
                                "endLine": max(1, f.claim.line_end),
                            },
                        }
                    }
                ],
                "partialFingerprints": {"dockdeskClaimId": f.claim.id},
            }
        )

    sarif: dict[str, Any] = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "dockdesk",
                        "version": __version__,
                        "informationUri": "https://github.com/srivatsa-source/dockdesk",
                        "rules": rules,
                    }
                },
                "results": results,
            }
        ],
    }
    return json.dumps(sarif, indent=2)
