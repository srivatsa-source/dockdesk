"""Fast fresh time-travel case miner (post-gate Step 5b).

Read-only git analysis. Finds doc-fix commits whose diff removes a reference to a
path/token that was removed by an earlier commit and is absent at the doc commit's
parent. Builds a path-removal index from the same commit scan so no per-token git
log calls are needed during mining.

Output schema matches eval/postgate_tt_fresh_bench.py `run`.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path
from typing import Any

from postgate_tt_fresh_bench import (
    FIX_RE,
    OUT_CASES,
    OUT_EXCLUDED,
    REPOS,
    ROOT,
    _build_removal_map,
    _is_doc,
    _path_variants,
    _scan_commits,
)

DOC_EXTS = {".md", ".mdx", ".rst", ".txt", ".mdc", ".markdown", ".adoc"}
FLAG_RE = re.compile(r"(?<![A-Za-z0-9_-])--[A-Za-z][A-Za-z0-9_-]*")
ENV_RE = re.compile(r"(?<![A-Za-z0-9_])[A-Z][A-Z0-9_]{2,}(?![A-Za-z0-9_])")
SCRIPT_RES = (
    re.compile(r"\b(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?([A-Za-z0-9_:-]+)"),
    re.compile(r"\bmake\s+(?:-[^\s]+\s+)*([A-Za-z0-9_.-]+)"),
    re.compile(r"\bjust\s+(?:-[^\s]+\s+)*([A-Za-z0-9_-]+)"),
)
VERSION_RE = re.compile(
    r"\b(Python|Node(?:\.js)?|Go|Rust)\s+v?(\d+(?:\.\d+)*)\+?", re.I
)
RUNTIME_ALIASES = {
    "python": "python", "node": "node", "node.js": "node", "go": "go", "rust": "rust",
}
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


def _git(repo: Path, *args: str, timeout: float = 180.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-c", "core.quotepath=false", "-C", str(repo), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=timeout, check=False,
    )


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


def _nonpath_tokens(line: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for m in FLAG_RE.finditer(line):
        out.append(("flag", m.group(0)))
    for m in ENV_RE.finditer(line):
        out.append(("env", m.group(0)))
    for pat in SCRIPT_RES:
        for m in pat.finditer(line):
            out.append(("script", m.group(1)))
    for m in VERSION_RE.finditer(line):
        runtime = RUNTIME_ALIASES.get(m.group(1).lower(), m.group(1).lower())
        out.append(("version", m.group(2)))
        out.append(("version", f"{runtime}:{m.group(2)}"))
    for m in re.finditer(r"\b(npm|pnpm|yarn|bun|uv|poetry|pipenv)\b", line, re.I):
        out.append(("manager", m.group(1).lower()))
    return list(dict.fromkeys(out))


def _tree_set(repo: Path, ref: str, cache: dict[str, set[str]]) -> set[str]:
    if ref not in cache:
        proc = _git(repo, "ls-tree", "-r", "--name-only", ref)
        cache[ref] = {
            p.strip().replace("\\", "/") for p in proc.stdout.splitlines() if p.strip()
        }
    return cache[ref]


def mine_repo(
    slug: str,
    rel: str,
    removal_map: dict[str, dict[str, dict[str, Any]]],
    limit: int,
    per_repo: int,
    original_keys: set[tuple[str, str, str]],
    max_scan: int = 220,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    from dockdesk.diff_since import _parse_unified_diff

    repo = ROOT / rel
    if not (repo / ".git").exists():
        return [], []
    commits = _scan_commits(repo, limit)
    idx_of = {c["sha"]: i for i, c in enumerate(commits)}

    path_rem: dict[str, tuple[str, int]] = {}
    for idx, c in enumerate(commits):
        for st, path in c["files"]:
            if st == "D":
                path_rem.setdefault(path, (c["sha"], idx))

    nonpath_rem: dict[str, dict[str, tuple[str, int]]] = {}
    for cat, tokens in removal_map.items():
        for key, info in tokens.items():
            if info.get("repo") != slug:
                continue
            tok = key.split("::", 1)[1]
            rem = info["rem"]
            if rem in idx_of:
                nonpath_rem.setdefault(cat, {})[tok] = (rem, idx_of[rem])
            else:
                anc = _git(repo, "merge-base", "--is-ancestor", rem, "HEAD")
                if anc.returncode == 0:
                    nonpath_rem.setdefault(cat, {})[tok] = (rem, len(commits) + 1)

    doc_commits = [
        c for c in commits
        if FIX_RE.search(c["subject"])
        and any(st != "D" and _is_doc(p) for st, p in c["files"])
    ]
    if not doc_commits:
        doc_commits = [
            c for c in commits
            if any(st != "D" and _is_doc(p) for st, p in c["files"])
        ][:120]

    kept: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    scanned = 0
    tree_cache: dict[str, set[str]] = {}
    for c in doc_commits:
        if len(kept) >= per_repo:
            break
        docs = [p for st, p in c["files"] if st != "D" and _is_doc(p)]
        if not docs or len(docs) > 40:
            continue
        scanned += 1
        if scanned > max_scan:
            break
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
            added_blob = "\n".join(
                text for h in f.hunks for _ln, text in h.added
            )
            for hunk in f.hunks:
                for old_ln, text in hunk.removed:
                    # Record external GitHub blob URLs that point at removed files.
                    for gm in GITHUB_URL_RE.finditer(text):
                        url_path = gm.group(2).rstrip(".,;:)")
                        hit = path_rem.get(url_path)
                        if hit and hit[1] > fix_idx:
                            excluded.append({
                                "repo_slug": slug,
                                "fix_sha": c["sha"],
                                "doc_path": f.old_path,
                                "line": old_ln,
                                "token": gm.group(0),
                                "reason": "external_url",
                                "rem_sha": hit[0],
                            })
                    for tok in _path_tokens(text):
                        if tok.lower().startswith(SKIP_PREFIXES):
                            continue
                        if tok in added_blob:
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
                        break
                    for cat, tok in _nonpath_tokens(text):
                        if tok in added_blob:
                            continue
                        entry = nonpath_rem.get(cat, {}).get(tok)
                        if not entry:
                            continue
                        rem_sha, rem_idx = entry
                        if rem_idx <= fix_idx:
                            continue
                        key = (slug, c["sha"], tok)
                        if key in original_keys:
                            continue
                        kept.append({
                            "repo_slug": slug,
                            "clone_rel": rel,
                            "fix_sha": c["sha"],
                            "subject": c["subject"],
                            "doc_path": f.old_path,
                            "line": old_ln,
                            "token": tok,
                            "tokens": [tok],
                            "variants": [],
                            "rem_sha": rem_sha,
                            "kind": {
                                "flag": "cli_flag", "env": "env_var",
                                "script": "cli_command", "version": "version",
                                "manager": "cli_command",
                            }.get(cat, cat),
                            "category": cat,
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
    return kept, excluded


def _task(
    payload: tuple[str, str, dict[str, Any], int, int, set[tuple[str, str, str]], int],
) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    slug, rel, removal_map, limit, per_repo, original_keys, max_scan = payload
    kept, excl = mine_repo(slug, rel, removal_map, limit, per_repo, original_keys, max_scan)
    return slug, kept, excl


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=2500)
    parser.add_argument("--per-repo", type=int, default=5)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--max-scan", type=int, default=220)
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
        original_keys.add((rec["repo"], rec["fix_sha"], rec.get("doc_path", "")))
    removal_map = _build_removal_map()
    print(
        "nonpath removal map: "
        + ", ".join(f"{k}={len(v)}" for k, v in removal_map.items()),
        flush=True,
    )
    cases: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    selected = REPOS
    if args.repos:
        selected = {s: REPOS[s] for s in args.repos}
    payloads = [
        (slug, rel, removal_map, args.limit, args.per_repo, original_keys, args.max_scan)
        for slug, rel in selected.items()
    ]
    by_slug: dict[str, tuple[list[dict[str, Any]], list[dict[str, Any]]]] = {}
    if args.workers > 1:
        from concurrent.futures import ProcessPoolExecutor, as_completed

        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            futs = [pool.submit(_task, p) for p in payloads]
            for fut in as_completed(futs):
                slug, kept, excl = fut.result()
                by_slug[slug] = (kept, excl)
                print(
                    f"TT-FAST {slug:35s} kept={len(kept):2d} excluded_ext={len(excl):2d}",
                    flush=True,
                )
    else:
        for p in payloads:
            slug, kept, excl = _task(p)
            by_slug[slug] = (kept, excl)
            print(
                f"TT-FAST {slug:35s} kept={len(kept):2d} excluded_ext={len(excl):2d}",
                flush=True,
            )
    for slug in selected:
        kept, excl = by_slug.get(slug, ([], []))
        cases.extend(kept)
        excluded.extend(excl)
    out_cases = Path(args.out) if args.out else OUT_CASES
    out_excl = (
        out_cases.with_name(out_cases.stem + "_excluded.json")
        if args.out else OUT_EXCLUDED
    )
    out_cases.write_text(json.dumps(cases, indent=2) + "\n", encoding="utf-8")
    out_excl.write_text(json.dumps(excluded, indent=2) + "\n", encoding="utf-8")
    print(
        f"\nTOTAL fresh cases={len(cases)} repos={len({c['repo_slug'] for c in cases})} "
        f"external_excluded={len(excluded)}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
