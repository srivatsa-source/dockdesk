"""Verify `file_path` claims against the repository filesystem and git rename history."""

from __future__ import annotations

import difflib
from pathlib import Path
from typing import Optional

import pathspec

from dockdesk.discovery import load_gitignore_spec
from dockdesk.extract.claims import Claim
from dockdesk.extract.markdown import KNOWN_EXACT_FILENAMES
from dockdesk.facts.index import FactIndex
from dockdesk.models import EditSuggestion, Finding

ROOT_MANIFEST_EXTRAS = frozenset({"dockdesk.yml", "dockdesk.yaml", "dockdesk.toml", "action.yml"})
BARE_ENTRYPOINT_NAMES = frozenset({
    "__init__.py", "__main__.py", "main.py", "index.js", "index.ts", "main.go", "main.rs",
})


_GENERIC_STEMS = frozenset({
    "skill", "readme", "index", "main", "app", "cli", "config", "settings", "types", "__init__",
})


def _fast_close_path(clean: str, all_rel_paths: list[str]) -> list[str]:
    """Pre-filter repo paths by extension and length before running difflib."""
    bname = Path(clean).name
    if len(all_rel_paths) <= 400:
        matches = difflib.get_close_matches(clean, all_rel_paths, n=1, cutoff=0.78)
    else:
        ext = Path(clean).suffix
        min_len = max(1, int(len(clean) * 0.65))
        max_len = int(len(clean) * 1.45) + 4
        cands = [
            p
            for p in all_rel_paths
            if min_len <= len(p) <= max_len
            and (not ext or p.endswith(ext) or Path(p).name == bname)
        ]
        if len(cands) > 400:
            # Prioritize exact basename matches, then same-prefix paths
            same_base = [p for p in cands if Path(p).name == bname]
            cands = same_base if same_base else cands[:400]
        matches = difflib.get_close_matches(clean, cands, n=1, cutoff=0.78)
    if matches:
        clean_p = Path(clean)
        match_p = Path(matches[0])
        stem_a = clean_p.stem
        stem_b = match_p.stem
        if stem_a and stem_b:
            stem_ratio = difflib.SequenceMatcher(None, stem_a, stem_b).ratio()
            if stem_ratio < 0.60:
                return []
            if stem_a.lower() in _GENERIC_STEMS and clean_p.parent.name and match_p.parent.name:
                parent_ratio = difflib.SequenceMatcher(
                    None, clean_p.parent.name, match_p.parent.name
                ).ratio()
                if parent_ratio < 0.65:
                    return []
    return matches


def verify_file_path(
    claim: Claim,
    index: FactIndex,
    repo_basenames: dict[str, list[str]],
    all_rel_paths: list[str],
    gitignore: Optional[pathspec.GitIgnoreSpec] = None,
    local_gitignore_cache: Optional[dict[Path, Optional[pathspec.GitIgnoreSpec]]] = None,
    all_rel_set: Optional[set[str]] = None,
    dir_tail_map: Optional[dict[str, list[str]]] = None,
) -> Finding:
    """Verify that a documented file or directory path exists in the repository."""
    norm = claim.normalized.strip()
    is_dir_claim = norm.endswith("/")
    clean = norm.rstrip("/")

    # Package subpath import specifier (e.g. `commander/esm.mjs`) is not a repo file path
    if "/" in clean and clean.split("/", 1)[0] in index.package_names:
        return Finding(
            claim=claim,
            status="UNVERIFIABLE",
            severity="info",
            message=f"{norm} matches package import specifier",
        )

    # Generated/ignored paths in root or doc-local .gitignore (e.g. htmlcov/index.html)
    doc_dir = (index.root / claim.doc_path).parent
    if doc_dir == index.root:
        local_gitignore = None
    elif local_gitignore_cache is not None:
        if doc_dir not in local_gitignore_cache:
            local_gitignore_cache[doc_dir] = load_gitignore_spec(doc_dir)
        local_gitignore = local_gitignore_cache[doc_dir]
    else:
        local_gitignore = load_gitignore_spec(doc_dir)
    for spec in (gitignore, local_gitignore):
        if spec and (spec.match_file(clean) or (is_dir_claim and spec.match_file(norm))):
            return Finding(
                claim=claim,
                status="UNVERIFIABLE",
                severity="info",
                message=f"{norm} is gitignored generated output",
            )

    candidates = [
        index.root / clean,
        doc_dir / clean,
    ]
    for cand in candidates:
        if cand.exists() and (not is_dir_claim or cand.is_dir()):
            try:
                rel = cand.resolve().relative_to(index.root).as_posix()
            except ValueError:
                rel = clean
            return Finding(
                claim=claim,
                status="VERIFIED",
                severity="info",
                message=f"path {norm} exists",
                evidence=[(rel, 1)],
            )

    # Monorepo / package-relative subpaths (e.g. `runtime/process.py`, `extensions/memory/`)
    if "/" in clean or is_dir_claim:
        suffix = f"/{clean}"
        if is_dir_claim:
            if dir_tail_map is not None:
                last_seg = clean.rsplit("/", 1)[-1]
                matched = next(
                    (
                        d
                        for d in dir_tail_map.get(last_seg, ())
                        if d == clean or d.endswith(suffix)
                    ),
                    None,
                )
            else:
                matched = next(
                    (p for p in all_rel_paths if p.startswith(f"{clean}/") or f"{suffix}/" in p),
                    None,
                )
        else:
            bname = clean.rsplit("/", 1)[-1]
            if all_rel_set is not None and clean in all_rel_set:
                matched = clean
            elif repo_basenames:
                matched = next(
                    (p for p in repo_basenames.get(bname, ()) if p.endswith(suffix)), None
                )
            else:
                matched = next(
                    (p for p in all_rel_paths if p == clean or p.endswith(suffix)), None
                )
        if matched is not None:
            return Finding(
                claim=claim,
                status="VERIFIED",
                severity="info",
                message=f"path `{norm}` matches `{matched}`",
                evidence=[(matched, 1)],
            )

    # Single filename without '/': check if a unique or matching file exists in repo
    if "/" not in clean and clean in repo_basenames:
        matches = repo_basenames[clean]
        return Finding(
            claim=claim,
            status="VERIFIED",
            severity="info",
            message=f"file {clean} exists at {matches[0]}",
            evidence=[(matches[0], 1)],
        )

    # Check git rename history first
    if clean in index.git_renames:
        new_path = index.git_renames[clean]
        return Finding(
            claim=claim,
            status="BROKEN",
            severity="error",
            message=f"path `{norm}` moved to `{new_path}`",
            evidence=[(new_path, 1)],
            suggestion=EditSuggestion(
                file=claim.doc_path,
                line_start=claim.line_start,
                line_end=claim.line_end,
                old_text=claim.raw_text,
                new_text=new_path + ("/" if is_dir_claim else ""),
                description=f"Update moved path to `{new_path}`",
            ),
            condition="moved_path",
        )

    if claim.metadata.get("tutorial_hint") or clean.startswith("../") or "__snapshots__" in clean:
        return Finding(
            claim=claim,
            status="UNVERIFIABLE",
            severity="info",
            message=f"path `{norm}` appears in tutorial or relative example context",
        )

    # Bare single filenames/dirs without `/` that are not known manifest files or git-renamed
    # are usually tutorial/example names; never fuzzy-flag them against unrelated repo files.
    if (
        "/" not in clean
        and (
            is_dir_claim
            or (clean not in KNOWN_EXACT_FILENAMES and clean not in ROOT_MANIFEST_EXTRAS)
        )
    ):
        return Finding(
            claim=claim,
            status="UNVERIFIABLE",
            severity="info",
            message=f"bare filename `{norm}` is not a repo-qualified path",
        )

    # Fuzzy close match against repo paths (never match directory claims against files)
    suggestion: Optional[EditSuggestion] = None
    hint_msg = ""
    close: list[str] = _fast_close_path(clean, all_rel_paths) if not is_dir_claim else []

    if close:
        target = close[0]
        hint_msg = f". did you mean `{target}`?"
        suggestion = EditSuggestion(
            file=claim.doc_path,
            line_start=claim.line_start,
            line_end=claim.line_end,
            old_text=claim.raw_text,
            new_text=target,
            description=f"Replace `{norm}` with `{target}`",
        )
        evidence_path = target
    else:
        parent = Path(clean).parent.as_posix()
        parent_exists = parent != "." and (index.root / parent).is_dir()
        first_seg = clean.split("/", 1)[0]
        known_project_root = first_seg in index.package_names or first_seg in index.cli_names
        is_dot_dir = first_seg.startswith(".")

        if parent_exists and not is_dot_dir:
            evidence_path = parent
        elif known_project_root:
            evidence_path = "."
        else:
            return Finding(
                claim=claim,
                status="UNVERIFIABLE",
                severity="info",
                message=f"path `{norm}` has no matching parent directory or rename history in repo",
            )

    return Finding(
        claim=claim,
        status="BROKEN",
        severity="error",
        message=f"path `{norm}` does not exist{hint_msg}",
        evidence=[(evidence_path, 1)],
        suggestion=suggestion,
        condition="missing_path",
    )
