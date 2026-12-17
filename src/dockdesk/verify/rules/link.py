"""Verify relative `link` claims and `#anchor` heading slugs."""

from __future__ import annotations

import difflib
import posixpath
import re
from functools import lru_cache
from pathlib import Path
from typing import Optional
from urllib.parse import unquote

from pathspec import GitIgnoreSpec

from dockdesk.discovery import load_gitignore_spec
from dockdesk.extract.claims import Claim
from dockdesk.extract.markdown import extract_heading_slugs
from dockdesk.facts.index import FactIndex
from dockdesk.models import EditSuggestion, Finding

MARKDOWN_EXTS = frozenset({".md", ".mdx", ".mdc"})
_VITEPRESS_INCLUDE_RE = re.compile(r"<!--\s*@include:\s*([^#\s>]+?)(?:#[^>\s]+)?\s*-->")
_MYST_LABEL_DEF_RE = re.compile(r"^\(([A-Za-z0-9_./:+-]+)\)=\s*$", re.M)
_LOCALE_SEGMENT_RE = re.compile(r"^[a-z]{2}(?:-[a-z0-9]{2,4})?$")
_INTERSPHINX_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]*:[^/]")
_PLACEHOLDER_RE = re.compile(r"^[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+$")


def _is_vitepress_doc(doc: Path, root: Path) -> bool:
    """Return True when the doc lives under a VitePress project (`.vitepress/`)."""
    try:
        rel_parent = doc.relative_to(root).parent
    except ValueError:
        resolved_root = root.resolve()
        resolved_doc = doc.resolve()
        try:
            rel_parent = resolved_doc.relative_to(resolved_root).parent
        except ValueError:
            return False
        cur = resolved_doc.parent
        while True:
            if (cur / ".vitepress").is_dir():
                return True
            if cur == resolved_root or cur.parent == cur:
                return False
            cur = cur.parent

    cur = root / rel_parent if str(rel_parent) != "." else root
    while True:
        if (cur / ".vitepress").is_dir():
            return True
        if cur == root or cur.parent == cur:
            return False
        cur = cur.parent


def _get_slugs(
    target: Path,
    rel_key: str,
    index: FactIndex,
    visited: Optional[set[str]] = None,
) -> set[str]:
    cached = index._markdown_headings_cache.get(rel_key)
    if cached is not None:
        return cached
    seen = visited if visited is not None else set()
    if rel_key in seen:
        return set()
    seen.add(rel_key)
    vitepress = _is_vitepress_doc(target, index.root)
    try:
        text = target.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        slugs: set[str] = set()
    else:
        slugs = extract_heading_slugs(text, vitepress=vitepress)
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
        for ext in (".md", ".mdx", ".rst"):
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


def _generated_html_sibling(target: Path) -> Optional[Path]:
    """Return the source doc for a rendered `.html` link, if one exists.

    Static-site generators (Jekyll, Sphinx, MkDocs) publish `foo.md` as
    `foo.html`, so a link written against the deployed site is not broken.
    """
    if target.suffix.lower() not in {".html", ".htm"}:
        return None
    for ext in (".md", ".mdx", ".mdc", ".markdown", ".rst"):
        candidate = target.with_suffix(ext)
        if candidate.is_file():
            return candidate
    return None


def _is_snippet_doc(doc_path: str) -> bool:
    return "snippets" in doc_path.split("/")[:-1]


def _snippet_target(clean: str, all_rel_paths: list[str]) -> Optional[str]:
    """Resolve a snippet's relative link by unique basename across the repo.

    Snippet fragments are inlined into pages in other directories, so their
    relative links are authored against the including page, not the fragment.
    """
    name = Path(clean).name
    if not name:
        return None
    matches = [p for p in all_rel_paths if Path(p).name == name]
    return matches[0] if len(matches) == 1 else None


_MKDOCSTRINGS_SYMBOL_RE = re.compile(r"^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*){2,}$")
_MKDOCSTRINGS_CONFIG_RE = re.compile(r"^mkdocs.*\.ya?ml$")


def _uses_mkdocstrings(root: Path) -> bool:
    for cfg in root.iterdir():
        if not cfg.is_file() or not _MKDOCSTRINGS_CONFIG_RE.match(cfg.name):
            continue
        try:
            if "mkdocstrings" in cfg.read_text(encoding="utf-8", errors="ignore"):
                return True
        except OSError:
            continue
    return False


@lru_cache(maxsize=16)
def _root_gitignore(root: Path) -> Optional[GitIgnoreSpec]:
    return load_gitignore_spec(root)


@lru_cache(maxsize=16)
def _mkdocs_config_text(root: Path) -> str:
    for name in ("mkdocs.yml", "mkdocs.yaml"):
        config = root / name
        if config.is_file():
            try:
                return config.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                return ""
    return ""


def _myst_labels(index: FactIndex, all_rel_paths: list[str]) -> dict[str, str]:
    """Map MyST `(label)=` definitions to their source doc, scanning docs once."""
    cached = index._myst_labels_cache
    if cached is not None:
        return cached
    labels: dict[str, str] = {}
    for rel in all_rel_paths:
        if Path(rel).suffix.lower() not in MARKDOWN_EXTS:
            continue
        try:
            text = (index.root / rel).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if ")=" not in text:
            continue
        for match in _MYST_LABEL_DEF_RE.finditer(text):
            labels.setdefault(match.group(1), rel)
    index._myst_labels_cache = labels
    return labels


def _generated_nav_target(
    target: Path, clean: str, index: FactIndex
) -> Optional[str]:
    """Return a gitignored target that the MkDocs config still builds, if any.

    Some MkDocs setups generate reference pages at build time and list them in
    `nav`; those pages are gitignored, so a missing file is not a broken link.
    """
    spec = _root_gitignore(index.root)
    if spec is None:
        return None
    try:
        rel = target.resolve().relative_to(index.root).as_posix()
    except ValueError:
        return None
    if not spec.match_file(rel):
        return None
    config_text = _mkdocs_config_text(index.root)
    if not config_text:
        return None
    if rel not in config_text and clean not in config_text:
        return None
    return rel


def _i18n_locale_fallback(
    doc_path: str,
    path_part: str,
    index: FactIndex,
    all_rel_set: Optional[set[str]],
    dir_set: Optional[set[str]],
) -> Optional[tuple[Path, str]]:
    """Resolve localized docs (e.g. `docs/de/docs/...`) against sibling `en/` fallback."""
    parts = doc_path.replace("\\", "/").split("/")[:-1]
    if not parts:
        return None
    doc_dir = "/".join(parts)
    norm_target = posixpath.normpath(f"{doc_dir}/{path_part}" if doc_dir else path_part)
    if norm_target == ".." or norm_target.startswith("../"):
        return None
    for idx_seg, seg in enumerate(parts):
        if seg == "en" or not _LOCALE_SEGMENT_RE.match(seg):
            continue
        prefix = "/".join(parts[:idx_seg])
        loc_root = f"{prefix}/{seg}/" if prefix else f"{seg}/"
        en_dir = f"{prefix}/en" if prefix else "en"
        if not norm_target.startswith(loc_root):
            continue
        en_dir_exists = (
            en_dir in dir_set if dir_set is not None else (index.root / en_dir).is_dir()
        )
        if not en_dir_exists:
            continue
        en_rel = f"{en_dir}/{norm_target[len(loc_root):]}"
        if all_rel_set is not None and dir_set is not None:
            hit = _fast_resolve_in_repo(en_rel, index, all_rel_set, dir_set)
            if hit is not None:
                return hit
        else:
            resolved = _resolve_doc_target((index.root / en_rel).resolve())
            if resolved is not None and resolved.exists():
                return resolved, en_rel
    return None


def _fast_resolve_in_repo(
    rel_posix: str,
    index: FactIndex,
    all_rel_set: set[str],
    dir_set: set[str],
) -> Optional[tuple[Path, str]]:
    """Resolve a repo-relative POSIX path against precomputed path sets without syscalls."""
    clean = rel_posix.rstrip("/")
    if not clean or clean == ".":
        return index.root, "."
    if clean == ".." or clean.startswith("../") or clean.startswith("/"):
        return None
    if clean in all_rel_set or clean in dir_set:
        return index.root / clean, clean
    if not Path(clean).suffix:
        for ext in (".md", ".mdx", ".rst"):
            cand = clean + ext
            if cand in all_rel_set:
                return index.root / cand, cand
    return None


def verify_link(
    claim: Claim,
    index: FactIndex,
    all_rel_paths: list[str],
    *,
    all_rel_set: Optional[set[str]] = None,
    dir_set: Optional[set[str]] = None,
) -> Finding:
    """Verify a relative markdown link and optional `#anchor` fragment."""
    raw = claim.normalized.strip()
    if "#" in raw:
        path_part, anchor = raw.split("#", 1)
    else:
        path_part, anchor = raw, ""

    path_part = unquote(path_part.split("?", 1)[0]).strip()
    anchor = unquote(anchor).strip()

    doc_abs = index.root / claim.doc_path
    fast_hit: Optional[tuple[Path, str]] = None
    if not path_part:
        target = doc_abs
        fast_hit = (doc_abs, claim.doc_path)
    else:
        clean_part = _strip_dot_slash(path_part)
        if all_rel_set is not None and dir_set is not None:
            doc_dir = posixpath.dirname(claim.doc_path)
            norm_doc_rel = posixpath.normpath(
                f"{doc_dir}/{path_part}" if doc_dir else path_part
            )
            fast_hit = _fast_resolve_in_repo(
                norm_doc_rel, index, all_rel_set, dir_set
            ) or _fast_resolve_in_repo(clean_part, index, all_rel_set, dir_set)
            if fast_hit is None and "public" in dir_set:
                pub_rel = posixpath.normpath(f"public/{clean_part.lstrip('/')}")
                fast_hit = _fast_resolve_in_repo(pub_rel, index, all_rel_set, dir_set)
            if fast_hit is None and (
                "mkdocs.yml" in all_rel_set or "mkdocs.yaml" in all_rel_set
            ):
                stripped_up = path_part
                while stripped_up.startswith("../"):
                    stripped_up = stripped_up[3:]
                if path_part.startswith("../"):
                    up_rel = posixpath.normpath(
                        f"{doc_dir}/{path_part[3:]}" if doc_dir else path_part[3:]
                    )
                    fast_hit = _fast_resolve_in_repo(up_rel, index, all_rel_set, dir_set)
                if fast_hit is None and "docs" in dir_set:
                    docs_rel = posixpath.normpath(f"docs/{stripped_up}")
                    fast_hit = _fast_resolve_in_repo(docs_rel, index, all_rel_set, dir_set)

        if fast_hit is not None:
            target = fast_hit[0]
        else:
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
                    (
                        (doc_abs.parent / path_part[3:]).resolve()
                        if path_part.startswith("../")
                        else None
                    ),
                    (index.root / "docs" / stripped_up).resolve() if docs_dir_ok else None,
                ]
                for mk_cand in candidates_mk:
                    if mk_cand is not None:
                        resolved = _resolve_doc_target(mk_cand)
                        if resolved is not None:
                            break
            target = resolved if resolved is not None else rel_to_doc

    if fast_hit is None and not target.exists():
        if raw.startswith("/") and not path_part.startswith("//"):
            return Finding(
                claim=claim,
                status="UNVERIFIABLE",
                severity="info",
                message=f"site-root web path `{raw}` is not resolved statically",
            )
        clean = _strip_dot_slash(path_part).rstrip("/")
        # Rendered `.html` links resolve to their checked-in `.md`/`.rst` source.
        html_source = _generated_html_sibling(target)
        if html_source is not None:
            try:
                rel_source = html_source.resolve().relative_to(index.root).as_posix()
            except ValueError:
                rel_source = html_source.as_posix()
            return Finding(
                claim=claim,
                status="VERIFIED",
                severity="info",
                message=f"link `{raw}` is published from `{rel_source}`",
                evidence=[(rel_source, 1)],
            )
        if _is_snippet_doc(claim.doc_path):
            snippet_target = _snippet_target(clean, all_rel_paths)
            if snippet_target is not None:
                return Finding(
                    claim=claim,
                    status="VERIFIED",
                    severity="info",
                    message=(
                        f"link `{raw}` resolves inside a snippet fragment to `{snippet_target}`"
                    ),
                    evidence=[(snippet_target, 1)],
                )
            return Finding(
                claim=claim,
                status="UNVERIFIABLE",
                severity="info",
                message=(
                    f"relative link `{raw}` in a snippet fragment resolves against "
                    "its including page"
                ),
            )
        # mkdocstrings autorefs: `[Label][package.module.Symbol]` is a Python
        # cross-reference, not a path relative to the doc.
        if _MKDOCSTRINGS_SYMBOL_RE.match(path_part) and _uses_mkdocstrings(index.root):
            return Finding(
                claim=claim,
                status="UNVERIFIABLE",
                severity="info",
                message=f"dotted Python symbol `{path_part}` is an mkdocstrings cross-reference",
            )
        # Generated API docs (e.g. mkdocstrings/typedoc `api/*.md`) build at compile time.
        clean_no_up = clean
        while clean_no_up.startswith("../"):
            clean_no_up = clean_no_up[3:]
        if _PLACEHOLDER_RE.match(path_part):
            return Finding(
                claim=claim,
                status="UNVERIFIABLE",
                severity="info",
                message=f"link target `{raw}` looks like a build-time placeholder token",
            )
        if claim.doc_path.lower().endswith(".rst") and _INTERSPHINX_RE.match(path_part):
            return Finding(
                claim=claim,
                status="UNVERIFIABLE",
                severity="info",
                message=f"`{raw}` is an intersphinx cross-reference to another project",
            )
        if (
            claim.doc_path.lower().endswith(".rst")
            and "/" not in path_part
            and any(ch.isspace() for ch in path_part)
            and not Path(path_part).suffix
        ):
            return Finding(
                claim=claim,
                status="UNVERIFIABLE",
                severity="info",
                message=f"`{raw}` is an RST section reference resolved by Sphinx",
            )
        label_rel = (
            _myst_labels(index, all_rel_paths).get(path_part)
            if not Path(path_part).suffix
            else None
        )
        if label_rel is not None:
            return Finding(
                claim=claim,
                status="VERIFIED",
                severity="info",
                message=f"MyST label `{path_part}` is defined in `{label_rel}`",
                evidence=[(label_rel, 1)],
            )
        locale_hit = _i18n_locale_fallback(
            claim.doc_path, path_part, index, all_rel_set, dir_set
        )
        if locale_hit is not None:
            return Finding(
                claim=claim,
                status="VERIFIED",
                severity="info",
                message=f"localized link `{raw}` falls back to `{locale_hit[1]}`",
                evidence=[(locale_hit[1], 1)],
            )
        generated = _generated_nav_target(target, clean_no_up, index)
        if generated is not None:
            return Finding(
                claim=claim,
                status="UNVERIFIABLE",
                severity="info",
                message=(
                    f"`{raw}` is generated at build time "
                    "(gitignored, listed in the MkDocs config)"
                ),
                evidence=[(generated, 1)],
            )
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

    if fast_hit is not None:
        rel_target = fast_hit[1]
    else:
        try:
            rel_target = target.resolve().relative_to(index.root).as_posix()
        except ValueError:
            rel_target = target.as_posix()

    if anchor:
        is_dir_target = (dir_set is not None and rel_target in dir_set) or (
            fast_hit is None and target.is_dir()
        )
        if is_dir_target:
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
            if not valid_slug and _is_vitepress_doc(target, index.root):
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
