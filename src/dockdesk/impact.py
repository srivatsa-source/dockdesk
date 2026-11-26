"""Impact analysis: map changed code and manifests to affected documentation claims."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

from dockdesk.extract.claims import Claim, ClaimKind
from dockdesk.facts.index import FactIndex
from dockdesk.models import Finding

MANIFEST_IMPACT_KINDS: dict[str, set[str]] = {
    "package.json": {
        ClaimKind.CLI_COMMAND.value, ClaimKind.VERSION.value, ClaimKind.CLI_FLAG.value
    },
    "pyproject.toml": {
        ClaimKind.CLI_COMMAND.value, ClaimKind.VERSION.value, ClaimKind.CLI_FLAG.value
    },
    "setup.py": {ClaimKind.VERSION.value, ClaimKind.CLI_FLAG.value},
    "setup.cfg": {ClaimKind.VERSION.value},
    "Cargo.toml": {ClaimKind.VERSION.value},
    "go.mod": {ClaimKind.VERSION.value},
    "Makefile": {ClaimKind.CLI_COMMAND.value},
    "justfile": {ClaimKind.CLI_COMMAND.value},
    "docker-compose.yml": {ClaimKind.CLI_COMMAND.value},
    "docker-compose.yaml": {ClaimKind.CLI_COMMAND.value},
    "compose.yml": {ClaimKind.CLI_COMMAND.value},
    "compose.yaml": {ClaimKind.CLI_COMMAND.value},
    ".nvmrc": {ClaimKind.VERSION.value},
    ".node-version": {ClaimKind.VERSION.value},
    ".python-version": {ClaimKind.VERSION.value},
}


@dataclass(frozen=True)
class ImpactItem:
    """A single documentation claim impacted by changed repository files."""

    claim: Claim
    reasons: list[str]
    changed_sources: list[str]


def _run_git_lines(root: Path, args: list[str]) -> list[str]:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=5.0,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if proc.returncode != 0:
        return []
    return [line.strip().replace("\\", "/") for line in proc.stdout.splitlines() if line.strip()]


def changed_files_since(root: Path, ref: str) -> list[str]:
    """Return POSIX relative paths changed relative to `ref` (including untracked files)."""
    diffed = _run_git_lines(root, ["diff", "--name-only", ref])
    if not diffed and ref != "HEAD":
        diffed = _run_git_lines(root, ["diff", "--name-only", f"{ref}...HEAD"])
    untracked = _run_git_lines(root, ["ls-files", "--others", "--exclude-standard"])
    combined = sorted(set(diffed) | set(untracked))
    return combined


def staged_files(root: Path) -> list[str]:
    """Return POSIX relative paths currently staged in the git index."""
    lines = _run_git_lines(root, ["diff", "--cached", "--name-only", "--diff-filter=ACMR"])
    return sorted(set(lines))


def compute_impact(
    claims: list[Claim],
    outcomes: list[Finding],
    index: FactIndex,
    changed_files: list[str],
) -> list[ImpactItem]:
    """Map changed repository files to the documentation claims that depend on them."""
    changed_set = {p.lstrip("./") for p in changed_files}
    if not changed_set:
        return []

    outcome_by_id = {f.claim.id: f for f in outcomes}

    # Collect facts defined inside changed files (flags, env vars, scripts, config keys)
    changed_fact_names: dict[str, set[str]] = {}
    for fact in index.facts:
        if fact.file in changed_set:
            changed_fact_names.setdefault(fact.name, set()).add(fact.file)

    changed_manifest_kinds: dict[str, list[str]] = {}
    for ch_file in changed_set:
        bname = Path(ch_file).name
        for kind in MANIFEST_IMPACT_KINDS.get(bname, set()):
            changed_manifest_kinds.setdefault(kind, []).append(ch_file)
        if bname.endswith(".lock") or bname in {"pnpm-lock.yaml", "package-lock.json", "yarn.lock"}:
            changed_manifest_kinds.setdefault(ClaimKind.CLI_COMMAND.value, []).append(ch_file)

    impacted: list[ImpactItem] = []
    for claim in claims:
        reasons: list[str] = []
        sources: set[str] = set()

        if claim.doc_path in changed_set:
            reasons.append("doc modified")
            sources.add(claim.doc_path)

        finding = outcome_by_id.get(claim.id)
        if finding:
            for ev_file, _ in finding.evidence:
                if ev_file in changed_set:
                    reasons.append(f"evidence `{ev_file}` changed")
                    sources.add(ev_file)

        if claim.kind in (ClaimKind.FILE_PATH.value, ClaimKind.LINK.value):
            target = claim.normalized.split("#", 1)[0].rstrip("/")
            if target in changed_set:
                reasons.append(f"referenced target `{target}` changed")
                sources.add(target)

        if claim.normalized in changed_fact_names:
            for src in changed_fact_names[claim.normalized]:
                reasons.append(f"fact `{claim.normalized}` in `{src}` changed")
                sources.add(src)

        if claim.kind in changed_manifest_kinds:
            for mfile in changed_manifest_kinds[claim.kind]:
                reasons.append(f"manifest `{mfile}` changed")
                sources.add(mfile)

        if reasons:
            impacted.append(
                ImpactItem(
                    claim=claim,
                    reasons=sorted(set(reasons)),
                    changed_sources=sorted(sources),
                )
            )

    impacted.sort(key=lambda item: (item.claim.doc_path, item.claim.line_start, item.claim.kind))
    return impacted


def format_impact_terminal(items: list[ImpactItem], changed_files: list[str]) -> str:
    """Format impacted claims concisely for terminal output."""
    lines: list[str] = []
    for item in items:
        c = item.claim
        src = ", ".join(item.changed_sources)
        lines.append(f"{c.doc_path}:{c.line_start}  {c.kind}  {c.normalized}  (via {src})")
    doc_cnt = len({i.claim.doc_path for i in items})
    lines.append(
        f"{len(items)} impacted claim(s) across {doc_cnt} doc file(s) "
        f"from {len(changed_files)} changed file(s)"
    )
    return "\n".join(lines)


def format_impact_json(items: list[ImpactItem], changed_files: list[str]) -> str:
    """Format impacted claims as JSON."""
    payload = {
        "changed_files": changed_files,
        "impacted_count": len(items),
        "impacted": [
            {
                "id": item.claim.id,
                "kind": item.claim.kind,
                "doc_path": item.claim.doc_path,
                "line_start": item.claim.line_start,
                "line_end": item.claim.line_end,
                "normalized": item.claim.normalized,
                "reasons": item.reasons,
                "changed_sources": item.changed_sources,
            }
            for item in items
        ],
    }
    return json.dumps(payload, indent=2)
