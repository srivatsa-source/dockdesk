"""Verify `version` claims against pyproject.toml, package.json, .nvmrc, go.mod, Cargo.toml."""

from __future__ import annotations

import re
from pathlib import Path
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


_DEV_PIN_FILES = frozenset({".python-version", ".nvmrc", ".node-version"})
_DOC_SITE_DIR_NAMES = frozenset({"site", "docs", "website", "web"})


def _select_relevant_manifests(
    manifest_facts: list[Fact], doc_path: str, doc_op: str
) -> list[Fact]:
    non_pins = [f for f in manifest_facts if Path(f.file).name not in _DEV_PIN_FILES]
    candidates = non_pins if non_pins else ([f for f in manifest_facts] if doc_op == "==" else [])
    if not candidates:
        return []

    # In monorepos with multiple manifests, prefer the nearest ancestor manifest for doc_path,
    # excluding doc-site package manifests (e.g. `services/site/package.json`) when the doc
    # describes the main project rather than the docs site itself.
    doc_parts = Path(doc_path.replace("\\", "/")).parts[:-1]
    product_cands = [
        f
        for f in candidates
        if not any(
            seg.lower() in _DOC_SITE_DIR_NAMES
            for seg in Path(f.file.replace("\\", "/")).parts[:-1]
        )
    ]
    pool = product_cands if product_cands else candidates
    scored: list[tuple[int, Fact]] = []
    for fact in pool:
        man_parts = Path(fact.file.replace("\\", "/")).parts[:-1]
        if len(man_parts) <= len(doc_parts) and doc_parts[: len(man_parts)] == man_parts:
            scored.append((len(man_parts), fact))
    if scored:
        best_depth = max(d for d, _ in scored)
        return [f for d, f in scored if d == best_depth]
    # No ancestor manifest matches `doc_path`; only fall back to shallow top-level/1-deep
    # manifests so isolated subpackages (e.g. `packages/data/app/package.json`) don't speak
    # for the whole repo.
    return [f for f in pool if len(Path(f.file.replace("\\", "/")).parts) <= 2]


def _version_subject_is_project(claim: Claim) -> bool:
    explicit = claim.metadata.get("project_subject")
    if isinstance(explicit, bool):
        return explicit
    return bool(
        re.search(
            r"\b(?:require(?:s|d|ing)?|support(?:s|ed|ing)?|install(?:s|ed|ing)?)\b",
            claim.raw_text,
            re.I,
        )
    )


def verify_version(claim: Claim, index: FactIndex) -> Finding:
    """Verify a documented runtime version requirement against manifests."""
    if ":" not in claim.normalized:
        return Finding(
            claim=claim, status="UNVERIFIABLE", severity="info", message="invalid version claim"
        )
    if not _version_subject_is_project(claim):
        return Finding(
            claim=claim,
            status="UNVERIFIABLE",
            severity="info",
            message="version claim subject is not the project requirement",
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

    relevant = _select_relevant_manifests(manifest_facts, claim.doc_path, doc_op)
    if not relevant:
        return Finding(
            claim=claim,
            status="UNVERIFIABLE",
            severity="info",
            message=f"only dev pin files define {runtime} version",
        )

    major_only = "." not in doc_raw
    for fact in relevant:
        man_parsed = _extract_min_constraint(fact.value)
        if man_parsed is None:
            continue
        man_op, man_tup, man_raw = man_parsed

        # Conflict if manifest requires >= M and doc claims D < M,
        # or if manifest is exact pin == M and doc claims different major == D.
        cmp_len = 1 if major_only else 2
        conflict = (man_op in (">=", "==") and doc_tup[:cmp_len] < man_tup[:cmp_len]) or (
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
                condition="version_mismatch",
            )

    return Finding(
        claim=claim,
        status="VERIFIED",
        severity="info",
        message=f"{runtime} {doc_raw} matches {manifest_facts[0].file}",
        evidence=[(f.file, f.line) for f in manifest_facts[:2]],
    )
