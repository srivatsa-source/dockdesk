"""Verify relative `link` claims and `#anchor` heading slugs."""

from __future__ import annotations

import difflib
import re
from pathlib import Path
from typing import Optional
from urllib.parse import unquote

from dockdesk.extract.claims import Claim
from dockdesk.extract.markdown import extract_heading_slugs
from dockdesk.facts.index import FactIndex
from dockdesk.models import EditSuggestion, Finding

MARKDOWN_EXTS = frozenset({".md", ".mdx", ".mdc"})
_VITEPRESS_INCLUDE_RE = re.compile(r"<!--\s*@include:\s*([^#\s>]+?)(?:#[^>\s]+)?\s*-->")


def _get_slugs(
    target: Path,
    rel_key: str,
    index: FactIndex,
    visited: Optional[set[Path]] = None,
) -> set[str]:
    cached = index._markdown_headings_cache.get(rel_key)
    if cached is not None:
        return cached
    resolved = target.resolve()
    seen = visited if visited is not None else set()
    if resolved in seen:
        return set()
    seen.add(resolved)
    try:
        text = target.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        slugs: set[str] = set()
    else:
        slugs = extract_heading_slugs(text)
        for m in _VITEPRESS_INCLUDE_RE.finditer(text):
            inc_rel = m.group(1).strip()
            inc_path = (target.parent / inc_rel).resolve()
            if inc_path.is_file():
                try:
                    inc_key = inc_path.relative_to(index.root).as_posix()
                except ValueError:
                    inc_key = inc_path.as_posix()
                slugs |= _get_slugs(inc_path, inc_key, index, seen)
    index._markdown_headings_cache[rel_key] = slugs
    return slugs


def _fast_close_link(clean: str, all_rel_paths: list[str]) -> list[str]:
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
    ][:400]
    return difflib.get_close_matches(clean, cands, n=1, cutoff=0.72)


def _strip_dot_slash(path_str: str) -> str:
    while path_str.startswith("./"):
        path_str = path_str[2:]
    return path_str


def _resolve_doc_target(cand: Path) -> Optional[Path]:
    if cand.exists():
        return cand
    if not cand.suffix:
        for ext in (".md", ".mdx"):
            with_ext = cand.with_suffix(ext)
            if with_ext.is_file():
                return with_ext
    parent = cand.parent
    if parent.is_dir():
        stem = cand.stem if cand.suffix else cand.name
        pat = re.compile(rf"^\d+-{re.escape(stem)}(?:\.mdx?)?$")
        try:
            for child in parent.iterdir():
                if pat.match(child.name):
                    if child.is_file():
                        return child
                    if child.is_dir():
                        for idx_name in ("index.mdx", "index.md", "README.md"):
                            if (child / idx_name).is_file():
                                return child / idx_name
        except OSError:
            pass
    return None


def _has_doc_build_generator(root: Path) -> bool:
    return any(
        (root / marker).exists()
        for marker in (
            "mkdocs.yml",
            "mkdocs.yaml",
            "typedoc.json",
            "typedoc.base.json",
            "docs/conf.py",
            "conf.py",
            "docs/.vitepress",
            ".vitepress",
        )
    )


def verify_link(claim: Claim, index: FactIndex, all_rel_paths: list[str]) -> Finding:
    """Verify a relative markdown link and optional `#anchor` fragment."""
    raw = claim.normalized.strip()
    if "#" in raw:
        path_part, anchor = raw.split("#", 1)
    else:
        path_part, anchor = raw, ""

    path_part = unquote(path_part.split("?", 1)[0]).strip()
    anchor = unquote(anchor).strip()

    doc_abs = index.root / claim.doc_path
    if not path_part:
        target = doc_abs
    else:
        clean_part = _strip_dot_slash(path_part)
        rel_to_doc = (doc_abs.parent / path_part).resolve()
        rel_to_root = (index.root / clean_part).resolve()
        resolved = _resolve_doc_target(rel_to_doc) or _resolve_doc_target(rel_to_root)
        if resolved is None and (index.root / "public").is_dir():
            pub_cand = (index.root / "public" / clean_part.lstrip("/")).resolve()
            resolved = _resolve_doc_target(pub_cand)
        if resolved is None and (
            (index.root / "mkdocs.yml").is_file() or (index.root / "mkdocs.yaml").is_file()
        ):
            stripped_up = path_part
            while stripped_up.startswith("../"):
                stripped_up = stripped_up[3:]
            docs_dir_ok = (index.root / "docs").is_dir()
            candidates_mk = [
                (doc_abs.parent / path_part[3:]).resolve() if path_part.startswith("../") else None,
                (index.root / "docs" / stripped_up).resolve() if docs_dir_ok else None,
            ]
            for mk_cand in candidates_mk:
                if mk_cand is not None:
                    resolved = _resolve_doc_target(mk_cand)
                    if resolved is not None:
                        break
        target = resolved if resolved is not None else rel_to_doc

    if not target.exists():
        if raw.startswith("/") and not path_part.startswith("//"):
            return Finding(
                claim=claim,
                status="UNVERIFIABLE",
                severity="info",
                message=f"site-root web path `{raw}` is not resolved statically",
            )
        clean = _strip_dot_slash(path_part).rstrip("/")
        # Generated API docs (e.g. mkdocstrings/typedoc `api/*.md`) build at compile time.
        clean_no_up = clean
        while clean_no_up.startswith("../"):
            clean_no_up = clean_no_up[3:]
        if (
            (clean_no_up.startswith("api/") or "/api/" in f"/{clean_no_up}")
            and _has_doc_build_generator(index.root)
            and not (index.root / "docs" / "api").is_dir()
        ):
            return Finding(
                claim=claim,
                status="UNVERIFIABLE",
                severity="info",
                message=f"generated API docs target `{raw}` is not checked into git",
            )
        suggestion: Optional[EditSuggestion] = None
        hint = ""
        ev_path = "."
        if clean in index.git_renames:
            new_p = index.git_renames[clean]
            hint = f" (moved to `{new_p}`)"
            ev_path = new_p
            suggestion = EditSuggestion(
                file=claim.doc_path,
                line_start=claim.line_start,
                line_end=claim.line_end,
                old_text=claim.raw_text,
                new_text=f"{new_p}#{anchor}" if anchor else new_p,
                description=f"Update moved link target to `{new_p}`",
            )
        else:
            close = _fast_close_link(clean, all_rel_paths)
            if close:
                ev_path = close[0]
                hint = f". did you mean `{close[0]}`?"
                suggestion = EditSuggestion(
                    file=claim.doc_path,
                    line_start=claim.line_start,
                    line_end=claim.line_end,
                    old_text=claim.raw_text,
                    new_text=f"{close[0]}#{anchor}" if anchor else close[0],
                    description=f"Replace link target with `{close[0]}`",
                )
        return Finding(
            claim=claim,
            status="BROKEN",
            severity="error",
            message=f"broken link `{raw}`: target not found{hint}",
            evidence=[(ev_path, 1)],
            suggestion=suggestion,
            condition="broken_link",
        )

    try:
        rel_target = target.resolve().relative_to(index.root).as_posix()
    except ValueError:
        rel_target = target.as_posix()

    if anchor:
        if target.is_dir():
            readme = next(
                (
                    target / name
                    for name in ("README.md", "readme.md", "index.md")
                    if (target / name).is_file()
                ),
                None,
            )
            if readme is None:
                return Finding(
                    claim=claim,
                    status="UNVERIFIABLE",
                    severity="info",
                    message=f"cannot verify anchor #{anchor} on directory {rel_target}",
                )
            target = readme
            rel_target = target.resolve().relative_to(index.root).as_posix()

        if target.suffix.lower() in MARKDOWN_EXTS:
            slugs = _get_slugs(target, rel_target, index)
            norm_anchor = anchor.lower()
            valid_slug = norm_anchor in slugs
            if not valid_slug and (
                (index.root / ".vitepress").is_dir()
                or (index.root / "docs" / ".vitepress").is_dir()
            ):
                collapsed = {re.sub(r"-{2,}", "-", s) for s in slugs}
                valid_slug = re.sub(r"-{2,}", "-", norm_anchor) in collapsed
            if not valid_slug:
                close_slug = difflib.get_close_matches(
                    norm_anchor, sorted(slugs), n=1, cutoff=0.65
                )
                hint = f". did you mean `#{close_slug[0]}`?" if close_slug else ""
                new_link = (
                    f"{path_part}#{close_slug[0]}" if path_part else f"#{close_slug[0]}"
                ) if close_slug else ""
                suggestion = (
                    EditSuggestion(
                        file=claim.doc_path,
                        line_start=claim.line_start,
                        line_end=claim.line_end,
                        old_text=claim.raw_text,
                        new_text=new_link,
                        description=f"Update broken anchor to `#{close_slug[0]}`",
                    )
                    if close_slug
                    else None
                )
                return Finding(
                    claim=claim,
                    status="BROKEN",
                    severity="error",
                    message=f"broken anchor `#{anchor}` in `{rel_target}`{hint}",
                    evidence=[(rel_target, 1)],
                    suggestion=suggestion,
                    condition="broken_anchor",
                )

    return Finding(
        claim=claim,
        status="VERIFIED",
        severity="info",
        message=f"link `{raw}` is valid",
        evidence=[(rel_target, 1)],
    )
