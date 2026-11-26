"""Verify `version` claims against pyproject.toml, package.json, .nvmrc, go.mod, Cargo.toml."""

from __future__ import annotations

import re
from typing import Optional

from dockdesk.extract.claims import Claim
from dockdesk.facts.index import FactIndex
from dockdesk.models import EditSuggestion, Fact, Finding


def _ver_tuple(ver: str) -> tuple[int, ...]:
    nums = [int(p) for p in re.findall(r"\d+", ver)]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums[:3])


def _extract_min_constraint(spec: str) -> Optional[tuple[str, tuple[int, ...], str]]:
    """Parse common version specs (`>=3.11`, `^18.0.0`, `~=3.10`, `20`) -> (op, tuple, raw_ver)."""
    spec = spec.strip()
    # Handle multi-clause specifiers like ">=3.9,<4.0"
    for part in spec.split(","):
        part = part.strip()
        m = re.match(r"^(>=|==|~=|>=|\^|~|v)?\s*(\d+(?:\.\d+)*)", part)
        if m:
            op = m.group(1) or "=="
            if op in ("^", "~", "~=", "v"):
                op = ">="
            raw_v = m.group(2)
            return op, _ver_tuple(raw_v), raw_v
    return None


def verify_version(claim: Claim, index: FactIndex) -> Finding:
    """Verify a documented runtime version requirement against manifests."""
    if ":" not in claim.normalized:
        return Finding(
            claim=claim, status="UNVERIFIABLE", severity="info", message="invalid version claim"
        )

    runtime, doc_spec = claim.normalized.split(":", 1)
    manifest_facts: list[Fact] = index.versions.get(runtime, [])
    if not manifest_facts:
        return Finding(
            claim=claim,
            status="UNVERIFIABLE",
            severity="info",
            message=f"no {runtime} version constraint found in manifests",
        )

    doc_parsed = _extract_min_constraint(doc_spec)
    if doc_parsed is None:
        return Finding(
            claim=claim, status="UNVERIFIABLE", severity="info", message="unparseable version"
        )
    doc_op, doc_tup, doc_raw = doc_parsed

    for fact in manifest_facts:
        man_parsed = _extract_min_constraint(fact.value)
        if man_parsed is None:
            continue
        man_op, man_tup, man_raw = man_parsed

        # Conflict if manifest requires >= M and doc claims D < M,
        # or if manifest is exact pin == M and doc claims different major == D.
        conflict = (man_op in (">=", "==") and doc_tup[:2] < man_tup[:2]) or (
            man_op == "==" and doc_op == "==" and doc_tup[0] != man_tup[0]
        )

        if conflict:
            return Finding(
                claim=claim,
                status="BROKEN",
                severity="error",
                message=(
                    f"{runtime} {doc_raw} documented, but {fact.file}:{fact.line} "
                    f"specifies `{fact.value}`"
                ),
                evidence=[(fact.file, fact.line)],
                suggestion=EditSuggestion(
                    file=claim.doc_path,
                    line_start=claim.line_start,
                    line_end=claim.line_end,
                    old_text=doc_raw,
                    new_text=man_raw,
                    description=f"Update {runtime} version to {man_raw}",
                ),
            )

    return Finding(
        claim=claim,
        status="VERIFIED",
        severity="info",
        message=f"{runtime} {doc_raw} matches {manifest_facts[0].file}",
        evidence=[(f.file, f.line) for f in manifest_facts[:2]],
    )
