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


def _fast_close_path(clean: str, all_rel_paths: list[str]) -> list[str]:
    """Pre-filter repo paths by extension and length before running difflib."""
    if len(all_rel_paths) <= 400:
        return difflib.get_close_matches(clean, all_rel_paths, n=1, cutoff=0.72)
    ext = Path(clean).suffix
    bname = Path(clean).name
    min_len = max(1, int(len(clean) * 0.65))
    max_len = int(len(clean) * 1.45) + 4
    cands = [
        p
        for p in all_rel_paths
        if min_len <= len(p) <= max_len and (not ext or p.endswith(ext) or Path(p).name == bname)
    ]
    if len(cands) > 400:
        # Prioritize exact basename matches, then same-prefix paths
        same_base = [p for p in cands if Path(p).name == bname]
        cands = same_base if same_base else cands[:400]
    return difflib.get_close_matches(clean, cands, n=1, cutoff=0.72)


def verify_file_path(
    claim: Claim,
    index: FactIndex,
    repo_basenames: dict[str, list[str]],
    all_rel_paths: list[str],
    gitignore: Optional[pathspec.GitIgnoreSpec] = None,
    local_gitignore_cache: Optional[dict[Path, Optional[pathspec.GitIgnoreSpec]]] = None,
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
        )

    # Fuzzy close match against repo paths or basenames
    suggestion: Optional[EditSuggestion] = None
    hint_msg = ""
    close = _fast_close_path(clean, all_rel_paths)
    if not close and "/" not in clean and clean not in BARE_ENTRYPOINT_NAMES:
        base_keys = list(repo_basenames.keys())
        if len(base_keys) > 400:
            ext = Path(clean).suffix
            base_keys = [k for k in base_keys if not ext or k.endswith(ext)][:400]
        close_base = difflib.get_close_matches(clean, base_keys, n=1, cutoff=0.80)
        if close_base:
            close = [repo_basenames[close_base[0]][0]]

    # Bare single filenames (e.g. `hello.py`, `launch.json`) without `/` that are not
    # known manifest/config files, git-renamed, or close typos are usually tutorial examples.
    if (
        "/" not in clean
        and not close
        and clean not in KNOWN_EXACT_FILENAMES
        and clean not in ROOT_MANIFEST_EXTRAS
    ):
        return Finding(
            claim=claim,
            status="UNVERIFIABLE",
            severity="info",
            message=f"bare filename `{norm}` is not a repo-qualified path",
        )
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
        evidence_path = parent if parent != "." and (index.root / parent).exists() else "."

    return Finding(
        claim=claim,
        status="BROKEN",
        severity="error",
        message=f"path `{norm}` does not exist{hint_msg}",
        evidence=[(evidence_path, 1)],
        suggestion=suggestion,
    )
