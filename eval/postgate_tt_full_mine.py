"""Mine fresh path time-travel cases from full local clones (no network).

A case is a doc-fix commit `fix` whose removed doc line contains a path token
that is absent from the parent tree, where an earlier non-merge commit `rem`
deleted that path (so `rem` is an ancestor of `fix^`). Doc commits are checked
newest-to-oldest; `FIX_RE` is not required so cases are independent of subject
wording. External GitHub blob URLs are recorded separately as out-of-scope.
"""

from __future__ import annotations

import argparse
import json
import posixpath
import re
import subprocess
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT_CASES = ROOT / "eval" / "postgate_tt_full_cases.json"
OUT_EXCLUDED = ROOT / "eval" / "postgate_tt_full_excluded.json"

DOC_EXTS = {".md", ".mdx", ".rst", ".txt", ".mdc", ".markdown", ".adoc"}
FLAG_RE = re.compile(r"(?<![A-Za-z0-9_-])--[A-Za-z][A-Za-z0-9_-]*")
ENV_RE = re.compile(r"(?<![A-Za-z0-9_])[A-Z][A-Z0-9_]{2,}(?![A-Za-z0-9_])")
PATH_RE = re.compile(
    r"(?:\.{0,2}/)?[\w@+~.-]+(?:/[\w@+~.-]+)+"
    r"(?:\.[A-Za-z0-9]{1,8})?"
    r"|[\w@+~.-]+\.(?:py|pyi|js|jsx|mjs|cjs|ts|tsx|mts|cts|go|rs|rb|sh|bash|"
    r"zsh|fish|php|java|kt|kts|swift|cs|lua|pl|pm|ex|exs|scala|vue|svelte|"
    r"json|toml|ya?ml|cfg|ini|md|mdx|rst|txt|mdc|markdown|adoc|html|css|scss)"
)
LINK_RE = re.compile(r"\]\(\s*([^)\s]+)")
GITHUB_URL_RE = re.compile(
    r"https?://github\.com/([^/\s]+/[^/\s]+)/(?:blob|tree)/[^/\s]+/([^)\s#?]+)"
)
SKIP_PREFIXES = ("http://", "https://", "mailto:", "tel:", "#", "data:", "ftp://")
FIX_RE = re.compile(
    r"(stale|outdated|obsolete|rename|renamed|remove|removed|drop|dropped|"
    r"deprecat|no longer|migrat|replace|delete|deleted|move|moved|redirect|"
    r"fix(?:es|ed)?\s+(?:doc|docs|path|link|flag|option|command|env|version)|"
    r"update(?:s|d)?\s+(?:doc|docs|path|link|flag|option|command|env|version)|"
    r"correct(?:s|ed)?|broken|typo)",
    re.I,
)

REPOS: dict[str, str] = {
    "pallets/flask": ".eval-cache/pallets__flask",
    "tiangolo/typer": ".eval-cache/tiangolo__typer",
    "encode/httpx": ".eval-cache/encode__httpx",
    "python-poetry/poetry": ".eval-cache/python-poetry__poetry",
    "Textualize/textual": ".eval-cache/Textualize__textual",
    "Aider-AI/aider": ".eval-cache/Aider-AI__aider",
    "langchain-ai/langchain": ".eval-cache/langchain-ai__langchain",
    "yargs/yargs": ".eval-cache/yargs__yargs",
    "cli/cli": ".eval-cache/cli__cli",
    "google-gemini/gemini-cli": ".eval-cache/google-gemini__gemini-cli",
    "cline/cline": ".eval-cache/cline__cline",
    "charmbracelet/glow": ".eval-cache/charmbracelet__glow",
    "goreleaser/goreleaser": ".eval-cache/goreleaser__goreleaser",
    "honojs/hono": ".eval-cache/honojs__hono",
    "psf/requests": ".eval-cache/freshrecall/psf__requests",
    "urllib3/urllib3": ".eval-cache/freshrecall/urllib3__urllib3",
    "encode/starlette": ".eval-cache/freshrecall/encode__starlette",
    "tiangolo/sqlmodel": ".eval-cache/freshrecall/tiangolo__sqlmodel",
    "pallets/werkzeug": ".eval-cache/freshrecall/pallets__werkzeug",
    "pallets/jinja": ".eval-cache/freshrecall/pallets__jinja",
    "aio-libs/aiohttp": ".eval-cache/freshrecall/aio-libs__aiohttp",
    "tox-dev/tox": ".eval-cache/freshrecall/tox-dev__tox",
    "mkdocs/mkdocs": ".eval-cache/freshrecall/mkdocs__mkdocs",
    "sphinx-doc/sphinx": ".eval-cache/freshrecall/sphinx-doc__sphinx",
    "pydantic/pydantic": ".eval-cache/freshrecall/pydantic__pydantic",
    "python-attrs/attrs": ".eval-cache/freshrecall/python-attrs__attrs",
    "pypa/packaging": ".eval-cache/freshrecall/pypa__packaging",
    "pypa/twine": ".eval-cache/freshrecall/pypa__twine",
    "python-trio/trio": ".eval-cache/freshrecall/python-trio__trio",
    "junegunn/fzf": ".eval-cache/freshrecall/junegunn__fzf",
    "spf13/cobra": ".eval-cache/freshrecall/spf13__cobra",
    "BurntSushi/ripgrep": ".eval-cache/freshrecall/BurntSushi__ripgrep",
    "expressjs/express": ".eval-cache/freshrecall/expressjs__express",
    "agronholm/anyio": ".eval-cache/freshrecall/agronholm__anyio",
    "aio-libs/multidict": ".eval-cache/freshrecall/aio-libs__multidict",
    "aio-libs/yarl": ".eval-cache/freshrecall/aio-libs__yarl",
    "axios/axios": ".eval-cache/freshrecall/axios__axios",
    "celery/celery": ".eval-cache/freshrecall/celery__celery",
    "clap-rs/clap": ".eval-cache/freshrecall/clap-rs__clap",
    "encode/httpcore": ".eval-cache/freshrecall/encode__httpcore",
    "encode/uvicorn": ".eval-cache/freshrecall/encode__uvicorn",
    "gin-gonic/gin": ".eval-cache/freshrecall/gin-gonic__gin",
    "hapijs/hapi": ".eval-cache/freshrecall/hapijs__hapi",
    "koajs/koa": ".eval-cache/freshrecall/koajs__koa",
    "labstack/echo": ".eval-cache/freshrecall/labstack__echo",
    "moment/moment": ".eval-cache/freshrecall/moment__moment",
    "psycopg/psycopg2": ".eval-cache/freshrecall/psycopg__psycopg2",
    "pypa/setuptools": ".eval-cache/freshrecall/pypa__setuptools",
    "pypa/virtualenv": ".eval-cache/freshrecall/pypa__virtualenv",
    "pytest-dev/pluggy": ".eval-cache/freshrecall/pytest-dev__pluggy",
    "python-hyper/h11": ".eval-cache/freshrecall/python-hyper__h11",
    "python-jsonschema/jsonschema": ".eval-cache/freshrecall/python-jsonschema__jsonschema",
    "python-telegram-bot/python-telegram-bot": (
        ".eval-cache/freshrecall/python-telegram-bot__python-telegram-bot"
    ),
    "scrapy/scrapy": ".eval-cache/freshrecall/scrapy__scrapy",
    "tox-dev/filelock": ".eval-cache/freshrecall/tox-dev__filelock",
    "tox-dev/platformdirs": ".eval-cache/freshrecall/tox-dev__platformdirs",
    "urfave/cli": ".eval-cache/freshrecall/urfave__cli",
}


def _git(repo: Path, *args: str, timeout: float = 120.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-c", "core.quotepath=false", "-C", str(repo), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=timeout, check=False,
    )


def _is_doc(path: str) -> bool:
    return Path(path).suffix.lower() in DOC_EXTS


def _norm(p: str) -> str:
    p = p.replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    return posixpath.normpath(p) if p else ""


def _path_variants(token: str, doc_path: str) -> list[str]:
    raw = token.strip().strip("<>\"'")
    if not raw or raw.lower().startswith(SKIP_PREFIXES):
        return []
    raw = raw.split("#", 1)[0].split("?", 1)[0]
    if not raw:
        return []
    doc_dir = posixpath.dirname(doc_path)
    bases = [raw.lstrip("/")] if raw.startswith("/") else [raw]
    if not raw.startswith("/"):
        bases.append(posixpath.join(doc_dir, raw))
    out: list[str] = []
    for base in bases:
        norm = _norm(base)
        if not norm or norm == "." or norm.startswith("../"):
            continue
        out.append(norm)
        stem, ext = posixpath.splitext(norm)
        if ext.lower() in DOC_EXTS:
            out.append(stem)
            if posixpath.basename(norm).startswith("index."):
                out.append(posixpath.dirname(norm))
        else:
            for suffix in (".md", ".mdx", ".rst", ".markdown"):
                out.append(norm + suffix)
            out.append(norm + "/index.md")
            out.append(norm + "/index.mdx")
    seen: set[str] = set()
    uniq: list[str] = []
    for p in out:
        p = p.rstrip("/")
        if p and p not in seen:
            seen.add(p)
            uniq.append(p)
    return uniq


def _path_tokens(line: str) -> list[str]:
    tokens: list[str] = []
    for m in LINK_RE.finditer(line):
        tokens.append(m.group(1))
    for m in PATH_RE.finditer(line):
        tokens.append(m.group(0))
    out: list[str] = []
    for tok in tokens:
        tok = tok.rstrip(".,;:)")
        if tok and tok.lower() not in {"http", "https"}:
            out.append(tok)
    return list(dict.fromkeys(out))


def _scan_commits(repo: Path, limit: int) -> list[dict[str, Any]]:
    proc = _git(
        repo, "log", f"-n{limit}", "--no-merges", "--no-renames",
        "--name-status", "--format=@@@%H%x09%s",
    )
    commits: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for line in proc.stdout.splitlines():
        if line.startswith("@@@"):
            if cur is not None:
                commits.append(cur)
            sha, subj = line[3:].split("\t", 1)
            cur = {"sha": sha, "subject": subj, "files": []}
        elif "\t" in line and cur is not None:
            st, path = line.split("\t", 1)
            cur["files"].append((st[:1], path))
    if cur is not None:
        commits.append(cur)
    return commits


def _tree_set(repo: Path, ref: str, cache: dict[str, set[str]]) -> set[str]:
    if ref not in cache:
        proc = _git(repo, "ls-tree", "-r", "--name-only", ref)
        cache[ref] = {
            p.strip().replace("\\", "/") for p in proc.stdout.splitlines() if p.strip()
        }
    return cache[ref]


def mine_repo(
    slug: str, rel: str, limit: int, max_scan: int, per_repo: int,
    original_keys: set[tuple[str, str, str]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    from dockdesk.diff_since import _parse_unified_diff

    repo = ROOT / rel
    if not (repo / ".git").exists():
        return [], [], 0
    commits = _scan_commits(repo, limit)
    idx_of = {c["sha"]: i for i, c in enumerate(commits)}
    path_rem: dict[str, tuple[str, int]] = {}
    for idx, c in enumerate(commits):
        for st, path in c["files"]:
            if st == "D":
                path_rem.setdefault(path, (c["sha"], idx))
    doc_commits = [
        c for c in commits
        if any(st != "D" and _is_doc(p) for st, p in c["files"])
    ]
    kept: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    scanned = 0
    tree_cache: dict[str, set[str]] = {}
    for c in doc_commits:
        if len(kept) >= per_repo or scanned >= max_scan:
            break
        docs = [p for st, p in c["files"] if st != "D" and _is_doc(p)]
        if not docs or len(docs) > 40:
            continue
        scanned += 1
        fix_idx = idx_of[c["sha"]]
        parent = f"{c['sha']}^"
        diff = _git(
            repo, "diff", "-M", "--unified=0", "--no-color", parent, c["sha"],
            "--", *docs[:40],
        )
        if diff.returncode != 0 or not diff.stdout:
            continue
        diffs = _parse_unified_diff(diff.stdout)
        if not diffs:
            continue
        tree_set: set[str] | None = None
        for f in diffs:
            if not f.old_path or not _is_doc(f.old_path):
                continue
            added_blob = "\n".join(text for h in f.hunks for _ln, text in h.added)
            for hunk in f.hunks:
                for old_ln, text in hunk.removed:
                    for m in GITHUB_URL_RE.finditer(text):
                        url_path = m.group(2).rstrip(".,;:)")
                        hit = path_rem.get(url_path)
                        if hit and hit[1] > fix_idx:
                            excluded.append({
                                "repo_slug": slug, "clone_rel": rel,
                                "fix_sha": c["sha"], "doc_path": f.old_path,
                                "line": old_ln, "token": m.group(0),
                                "reason": "external_url", "rem_sha": hit[0],
                            })
                    for tok in _path_tokens(text):
                        if tok.lower().startswith(SKIP_PREFIXES) or tok in added_blob:
                            continue
                        variants = _path_variants(tok, f.old_path)
                        if not variants:
                            continue
                        rem_info = None
                        for v in variants:
                            if v in path_rem and path_rem[v][1] > fix_idx:
                                rem_info = path_rem[v]
                                break
                        if rem_info is None:
                            continue
                        if tree_set is None:
                            tree_set = _tree_set(repo, parent, tree_cache)
                        if any(v in tree_set for v in variants):
                            continue
                        key = (slug, c["sha"], tok)
                        if key in original_keys:
                            continue
                        ext = Path(variants[0]).suffix.lower()
                        kind = "link" if ext in DOC_EXTS else "file_path"
                        kept.append({
                            "repo_slug": slug,
                            "clone_rel": rel,
                            "fix_sha": c["sha"],
                            "subject": c["subject"],
                            "doc_path": f.old_path,
                            "line": old_ln,
                            "token": tok,
                            "tokens": [tok],
                            "variants": variants,
                            "rem_sha": rem_info[0],
                            "kind": kind,
                            "removed_line": text.strip(),
                        })
                        if len(kept) >= per_repo:
                            break
                    if len(kept) >= per_repo:
                        break
                if len(kept) >= per_repo:
                    break
            if len(kept) >= per_repo:
                break
    return kept, excluded, len(commits)


def _task(
    payload: tuple[str, str, int, int, int, set[tuple[str, str, str]]],
) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]], int]:
    slug, rel, limit, max_scan, per_repo, original_keys = payload
    kept, excl, ncommits = mine_repo(slug, rel, limit, max_scan, per_repo, original_keys)
    return slug, kept, excl, ncommits


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=8000)
    parser.add_argument("--max-scan", type=int, default=600)
    parser.add_argument("--per-repo", type=int, default=5)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--repos", nargs="*", default=None)
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    original = json.loads(
        (ROOT / "eval" / "stage10_tt_since_results.json").read_text(encoding="utf-8")
    )
    original_keys: set[tuple[str, str, str]] = set()
    for rec in original:
        for tok in rec.get("tokens", []):
            original_keys.add((rec["repo"], rec["fix_sha"], tok))
    selected = REPOS
    if args.repos:
        selected = {s: REPOS[s] for s in args.repos}
    payloads = [
        (slug, rel, args.limit, args.max_scan, args.per_repo, original_keys)
        for slug, rel in selected.items()
    ]
    by_slug: dict[str, tuple[list[dict[str, Any]], list[dict[str, Any]], int]] = {}
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futs = [pool.submit(_task, p) for p in payloads]
        for fut in as_completed(futs):
            slug, kept, excl, ncommits = fut.result()
            by_slug[slug] = (kept, excl, ncommits)
            print(
                f"FULL-MINE {slug:30s} commits={ncommits:5d} "
                f"kept={len(kept):2d} excl={len(excl):2d}",
                flush=True,
            )
    cases: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    for slug in selected:
        kept, excl, _ = by_slug.get(slug, ([], [], 0))
        cases.extend(kept)
        excluded.extend(excl)
    out_cases = Path(args.out) if args.out else OUT_CASES
    out_excl = out_cases.with_name(out_cases.stem + "_excluded.json")
    out_cases.write_text(json.dumps(cases, indent=2) + "\n", encoding="utf-8")
    out_excl.write_text(json.dumps(excluded, indent=2) + "\n", encoding="utf-8")
    print(
        f"TOTAL full-clone fresh cases={len(cases)} "
        f"repos={len({c['repo_slug'] for c in cases})} excluded={len(excluded)}"
    )
    for c in cases:
        line = c["removed_line"][:90].encode("ascii", "replace").decode()
        print(
            " ", c["repo_slug"], c["fix_sha"][:8],
            c["doc_path"] + ":" + str(c["line"]), c["token"],
            "<-", c["rem_sha"][:8], c["kind"], "|", line,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
