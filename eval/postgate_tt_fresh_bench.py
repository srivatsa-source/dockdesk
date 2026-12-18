"""Post-gate Step 5b: fresh time-travel recall cases and benchmark.

Read-only git analysis. Never imports, installs, builds, or runs target repo code.
Mining starts from doc-fix commits: a documentation line removes a path token, the
path is absent at the parent tree, and a `--diff-filter=D` commit is found that
deleted that path before the doc fix. Each case is therefore a real removal commit
plus a doc line that still referenced the removed path at `fix^`.

Original Stage 10 TT01-TT15 are rerun under the frozen ruleset but labeled TUNED.
External-URL cases are excluded from in-scope recall and listed in the report.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import posixpath
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".eval-cache"
OUT_CASES = ROOT / "eval" / "postgate_tt_fresh_cases.json"
OUT_EXCLUDED = ROOT / "eval" / "postgate_tt_excluded.json"
OUT_RESULTS = ROOT / "eval" / "postgate_tt_fresh_results.json"

REPOS: dict[str, str] = {
    "httpie/cli": ".eval-cache/timetravel/httpie__cli",
    "openai/openai-agents-python": ".eval-cache/timetravel/openai__openai-agents-python",
    "pydantic/pydantic-ai": ".eval-cache/timetravel/pydantic__pydantic-ai",
    "simonw/llm": ".eval-cache/timetravel/simonw__llm",
    "sst/opencode": ".eval-cache/timetravel/sst__opencode",
    "tj/commander.js": ".eval-cache/timetravel/tj__commander.js",
    "vercel/ai": ".eval-cache/timetravel/vercel__ai",
    "psf/black": ".eval-cache/tt-black",
    "pallets/click": ".eval-cache/tt-click",
    "simonw/datasette": ".eval-cache/tt-datasette",
    "pre-commit/pre-commit": ".eval-cache/tt-precommit",
    "modelcontextprotocol/python-sdk": ".eval-cache/postgate/modelcontextprotocol__python-sdk",
    "mitmproxy/mitmproxy": ".eval-cache/postgate/mitmproxy__mitmproxy",
    "modelcontextprotocol/typescript-sdk": (
        ".eval-cache/postgate/modelcontextprotocol__typescript-sdk"
    ),
    "Textualize/rich": ".eval-cache/postgate/Textualize__rich",
    "pypa/pip": ".eval-cache/postgate/pypa__pip",
    "pytest-dev/pytest": ".eval-cache/postgate/pytest-dev__pytest",
    "python/mypy": ".eval-cache/postgate/python__mypy",
    "fastapi/fastapi": ".eval-cache/postgate/fastapi__fastapi",
    "astral-sh/uv": ".eval-cache/postgate/astral-sh__uv",
    "vitejs/vite": ".eval-cache/postgate/vitejs__vite",
    "go-task/task": ".eval-cache/postgate/go-task__task",
}

DOC_EXTS = {".md", ".mdx", ".rst", ".txt", ".mdc", ".markdown", ".adoc"}
FIX_RE = re.compile(
    r"(stale|outdated|obsolete|rename|renamed|remove|removed|drop|dropped|"
    r"deprecat|no longer|migrat|replace|delete|deleted|move|moved|redirect|"
    r"fix(?:es|ed)?\s+(?:doc|docs|path|link|flag|option|command|env|version)|"
    r"update(?:s|d)?\s+(?:doc|docs|path|link|flag|option|command|env|version)|"
    r"correct(?:s|ed)?|broken|typo)",
    re.I,
)
PATH_RE = re.compile(
    r"(?:\.{0,2}/)?[\w@+~.-]+(?:/[\w@+~.-]+)+"
    r"(?:\.[A-Za-z0-9]{1,8})?"
    r"|[\w@+~.-]+\.(?:py|pyi|js|jsx|mjs|cjs|ts|tsx|mts|cts|go|rs|rb|sh|bash|"
    r"zsh|fish|php|java|kt|kts|swift|cs|lua|pl|pm|ex|exs|scala|vue|svelte|"
    r"json|toml|ya?ml|cfg|ini|md|mdx|rst|txt|mdc|markdown|adoc|html|css|scss)"
)
LINK_RE = re.compile(r"\]\(\s*([^)\s]+)")
SKIP_PREFIXES = ("http://", "https://", "mailto:", "tel:", "#", "data:", "ftp://")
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



def _git(repo: Path, *args: str, timeout: float = 120.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-c", "core.quotepath=false", "-C", str(repo), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=timeout, check=False,
    )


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


def _is_doc(path: str) -> bool:
    return Path(path).suffix.lower() in DOC_EXTS


def _tree_paths(repo: Path, ref: str) -> set[str]:
    proc = _git(repo, "ls-tree", "-r", "--name-only", ref)
    if proc.returncode != 0:
        return set()
    return {p.strip().replace("\\", "/") for p in proc.stdout.splitlines() if p.strip()}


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
    bases: list[str] = []
    if raw.startswith("/"):
        bases.append(raw.lstrip("/"))
    else:
        bases.append(raw)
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


def _extract_path_tokens(line: str) -> list[str]:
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


def _deleted_path_commit(repo: Path, ref: str, candidates: list[str]) -> str | None:
    for cand in candidates:
        proc = _git(
            repo, "log", "--no-renames", "--diff-filter=D", "--format=%H",
            "-n1", ref, "--", cand,
        )
        sha = proc.stdout.strip().splitlines()
        if sha:
            return sha[0]
    return None


def _build_removal_map() -> dict[str, dict[str, dict[str, Any]]]:
    """Map removed token -> {rem_sha, kind} from the fresh precision commits."""
    from dockdesk.diff_since import (
        _collect_hunk_candidates,
        _extract_runtime_constraints,
        _load_json_scripts,
        _load_toml_scripts,
        _package_manager_from_text,
        _parse_just_targets,
        _parse_make_targets,
        _parse_unified_diff,
    )

    out: dict[str, dict[str, dict[str, Any]]] = {
        "flag": {}, "env": {}, "script": {}, "version": {}, "manager": {},
    }
    p = ROOT / "eval" / "postgate_since_fresh_commits.json"
    if not p.is_file():
        return out
    items = json.loads(p.read_text(encoding="utf-8"))
    for item in items:
        repo = ROOT / item["clone_rel"]
        sha = item["sha"]
        rslug = item["repo"]
        diff = _git(repo, "diff", "-M", "--unified=0", "--no-color", f"{sha}^", sha)
        if diff.returncode != 0:
            continue
        diffs = _parse_unified_diff(diff.stdout)
        for cat, toks in _collect_hunk_candidates(diffs).items():
            for tok in toks:
                out.setdefault(cat, {}).setdefault(
                    f"{rslug}::{tok.token}",
                    {"rem": sha, "new": tok.new_token, "repo": rslug},
                )
        # Manifest script/version/package-manager removals.
        for path in item.get("files", []):
            name = Path(path).name
            lower = name.lower()
            if lower not in {
                "package.json", "pyproject.toml", "makefile",
                "gnumakefile", "justfile",
            }:
                continue
            old_text = _git(repo, "show", f"{sha}^:{path}", timeout=60.0)
            new_text = _git(repo, "show", f"{sha}:{path}", timeout=60.0)
            if old_text.returncode != 0 or new_text.returncode != 0:
                continue
            old, new = old_text.stdout, new_text.stdout
            if lower == "package.json":
                old_s = _load_json_scripts(old)
                new_s = _load_json_scripts(new)
                for name_s in set(old_s) - set(new_s):
                    out.setdefault("script", {}).setdefault(
                        f"{rslug}::{name_s}",
                        {"rem": sha, "new": "", "script_type": "package_json", "repo": rslug},
                    )
                opm = _package_manager_from_text(old)
                npm = _package_manager_from_text(new)
                if opm and npm and opm != npm:
                    out.setdefault("manager", {}).setdefault(
                        f"{rslug}::{opm}", {"rem": sha, "new": npm, "repo": rslug}
                    )
            elif lower == "pyproject.toml":
                old_s = _load_toml_scripts(old)
                new_s = _load_toml_scripts(new)
                for name_s in set(old_s) - set(new_s):
                    out.setdefault("script", {}).setdefault(
                        f"{rslug}::{name_s}",
                        {"rem": sha, "new": "", "script_type": "console", "repo": rslug},
                    )
            elif lower == "justfile":
                old_t = _parse_just_targets(old)
                new_t = _parse_just_targets(new)
                for name_s in set(old_t) - set(new_t):
                    out.setdefault("script", {}).setdefault(
                        f"{rslug}::{name_s}",
                        {"rem": sha, "new": "", "script_type": "just", "repo": rslug},
                    )
            else:
                old_t = _parse_make_targets(old)
                new_t = _parse_make_targets(new)
                for name_s in set(old_t) - set(new_t):
                    out.setdefault("script", {}).setdefault(
                        f"{rslug}::{name_s}",
                        {"rem": sha, "new": "", "script_type": "make", "repo": rslug},
                    )
            old_rt = _extract_runtime_constraints(path, old)
            new_rt = _extract_runtime_constraints(path, new)
            for rt, oc in old_rt.items():
                nc = new_rt.get(rt)
                if not nc or nc.constraint == oc.constraint:
                    continue
                old_ver = re.search(r"\d+(?:\.\d+)*", oc.constraint)
                new_ver = re.search(r"\d+(?:\.\d+)*", nc.constraint)
                if old_ver and new_ver and old_ver.group(0) != new_ver.group(0):
                    out.setdefault("version", {}).setdefault(
                        f"{rslug}::{old_ver.group(0)}",
                        {"rem": sha, "runtime": rt, "new": new_ver.group(0), "repo": rslug},
                    )
                    out.setdefault("version", {}).setdefault(
                        f"{rslug}::{rt}:{old_ver.group(0)}",
                        {"rem": sha, "runtime": rt, "new": new_ver.group(0), "repo": rslug},
                    )
    return out


def _extract_nonpath_tokens(line: str) -> list[tuple[str, str]]:
    """Return (category, token) candidates from a removed documentation line."""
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


def _find_doc_fix_candidates(
    repo: Path,
    limit: int,
    removal_map: dict[str, dict[str, dict[str, Any]]],
    max_scan: int = 90,
    max_found: int = 8,
) -> list[dict[str, Any]]:
    from dockdesk.diff_since import _parse_unified_diff

    commits = _scan_commits(repo, limit)
    out: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    scanned = 0
    for c in commits:
        if not FIX_RE.search(c["subject"]):
            continue
        docs = [p for st, p in c["files"] if st != "D" and _is_doc(p)]
        if not docs:
            continue
        scanned += 1
        if scanned > max_scan or len(out) >= max_found:
            break
        parent = f"{c['sha']}^"
        diff = _git(
            repo, "diff", "-M", "--unified=0", "--no-color", parent, c["sha"],
            "--", *docs[:30],
        )
        if diff.returncode != 0 or not diff.stdout:
            continue
        diffs = _parse_unified_diff(diff.stdout)
        if not diffs:
            continue
        tree = _tree_paths(repo, parent)
        for f in diffs:
            if not f.old_path or not _is_doc(f.old_path):
                continue
            added_blob = "\n".join(text for h in f.hunks for _ln, text in h.added)
            for hunk in f.hunks:
                for old_ln, text in hunk.removed:
                    for tok in _extract_path_tokens(text):
                        if tok in added_blob:
                            continue
                        if tok.lower().startswith(SKIP_PREFIXES):
                            excluded.append({
                                "fix_sha": c["sha"], "doc_path": f.old_path,
                                "line": old_ln, "token": tok, "reason": "external_url",
                            })
                            continue
                        variants = _path_variants(tok, f.old_path)
                        if not variants:
                            continue
                        if any(v in tree for v in variants):
                            continue
                        rem = _deleted_path_commit(repo, parent, variants)
                        if not rem:
                            continue
                        out.append({
                            "fix_sha": c["sha"],
                            "subject": c["subject"],
                            "doc_path": f.old_path,
                            "line": old_ln,
                            "token": tok,
                            "tokens": [tok],
                            "variants": variants,
                            "rem_sha": rem,
                            "kind": "link" if any(
                                v.lower().endswith((".md", ".mdx", ".rst")) for v in variants
                            ) else "file_path",
                            "removed_line": text.strip(),
                        })
                    for cat, tok in _extract_nonpath_tokens(text):
                        if tok in added_blob:
                            continue
                        entry = removal_map.get(cat, {}).get(tok)
                        if not entry:
                            continue
                        rem = entry["rem"]
                        anc = _git(repo, "merge-base", "--is-ancestor", rem, parent)
                        if anc.returncode != 0:
                            continue
                        out.append({
                            "fix_sha": c["sha"],
                            "subject": c["subject"],
                            "doc_path": f.old_path,
                            "line": old_ln,
                            "token": tok,
                            "tokens": [tok],
                            "variants": [],
                            "rem_sha": rem,
                            "kind": {
                                "flag": "cli_flag", "env": "env_var",
                                "script": "cli_command", "version": "version",
                                "manager": "cli_command",
                            }.get(cat, cat),
                            "category": cat,
                            "removed_line": text.strip(),
                        })
    return out


def mine(limit: int, per_repo: int) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    removal_map = _build_removal_map()
    print(
        "removal map: " + ", ".join(f"{k}={len(v)}" for k, v in removal_map.items()),
        flush=True,
    )
    for slug, rel in REPOS.items():
        repo = ROOT / rel
        if not (repo / ".git").exists():
            continue
        found = _find_doc_fix_candidates(
            repo, limit, removal_map,
            max_scan=max(40, per_repo * 25), max_found=per_repo * 3,
        )
        kept = 0
        for cand in found:
            key = (slug, cand["fix_sha"], cand["token"])
            if key in seen:
                continue
            seen.add(key)
            cand["repo_slug"] = slug
            cand["clone_rel"] = rel
            cases.append(cand)
            kept += 1
            if kept >= per_repo:
                break
        print(f"TT-MINE {slug:35s} found={len(found):3d} kept={kept:2d}", flush=True)
    OUT_CASES.write_text(json.dumps(cases, indent=2) + "\n", encoding="utf-8")
    OUT_EXCLUDED.write_text(json.dumps(excluded, indent=2) + "\n", encoding="utf-8")
    print(
        f"\nTOTAL fresh cases={len(cases)} "
        f"repos={len({c['repo_slug'] for c in cases})}",
        flush=True,
    )
    return cases


def _worktree_for(slug: str, base_repo: Path, wt_root: Path) -> Path:
    wt = wt_root / ("tt_" + slug.replace("/", "__"))
    if (wt / ".git").exists():
        return wt
    if wt.exists():
        subprocess.run(
            ["git", "-C", str(base_repo), "worktree", "remove", "--force", str(wt)],
            capture_output=True,
        )
        shutil.rmtree(wt, ignore_errors=True)
    wt_root.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["git", "-C", str(base_repo), "worktree", "add", "--detach", "--force", str(wt), "HEAD"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"worktree add failed for {slug}: {proc.stderr[:300]}")
    return wt


def _deleted_lines(repo: Path, fix_sha: str, doc_path: str) -> list[int]:
    diff = _git(repo, "show", "-U0", "--format=", fix_sha, "--", doc_path)
    lines: list[int] = []
    for raw in diff.stdout.splitlines():
        if raw.startswith("@@ "):
            old_spec = raw.split(" ", 3)[1][1:]
            if "," in old_spec:
                s, c = old_spec.split(",", 1)
                start, count = int(s), int(c)
            else:
                start, count = int(old_spec), 1
            if count > 0:
                lines.extend(range(start, start + count))
    return lines


def _load_original_cases() -> list[dict[str, Any]]:
    p = ROOT / "eval" / "stage10_tt_since_results.json"
    if not p.is_file():
        return []
    data = json.loads(p.read_text(encoding="utf-8"))
    out: list[dict[str, Any]] = []
    for rec in data:
        out.append({
            "repo_slug": rec["repo"],
            "clone_rel": rec.get("clone_rel") or _clone_rel_for(rec["repo"]),
            "fix_sha": rec["fix_sha"],
            "rem_sha": rec["rem_sha"],
            "doc_path": rec["doc_path"],
            "tokens": rec["tokens"],
            "kind": rec["kind"],
            "source": "stage10_tuned",
            "external_url": rec["cid"] in {"TT04", "TT10", "TT15"},
            "cid": rec["cid"],
        })
    return out


def _clone_rel_for(slug: str) -> str:
    mapping = {
        "httpie/cli": "tt-httpie",
        "pallets/click": "tt-click",
        "psf/black": "tt-black",
        "openai/openai-agents-python": "timetravel/openai__openai-agents-python",
        "pydantic/pydantic-ai": "timetravel/pydantic__pydantic-ai",
        "vercel/ai": "timetravel/vercel__ai",
    }
    return mapping.get(slug, "")


def _hit(
    findings: list[dict[str, Any]], case: dict[str, Any], deleted: list[int]
) -> list[dict[str, Any]]:
    tokens = case.get("tokens") or [case.get("token", "")]
    out: list[dict[str, Any]] = []
    for f in findings:
        if (f.get("doc_path") or "").replace("\\", "/") != case["doc_path"]:
            continue
        blob = (
            f"{f.get('raw_text', '')} {f.get('normalized', '')} {f.get('message', '')}"
        ).lower()
        if f.get("line_start") in deleted or any(t and t.lower() in blob for t in tokens):
            out.append(f)
    return out


def run(cases: list[dict[str, Any]]) -> int:
    wt_root = CACHE / "tt-fresh-worktrees"
    run_env = dict(os.environ)
    run_env["GIT_NO_LAZY_FETCH"] = "1"
    results: list[dict[str, Any]] = []
    worktrees: dict[str, Path] = {}
    try:
        for idx, case in enumerate(cases, 1):
            slug = case["repo_slug"]
            clone_rel = case.get("clone_rel") or _clone_rel_for(slug)
            base_repo = ROOT / ".eval-cache" / clone_rel
            if not (base_repo / ".git").exists():
                print(f"SKIP clone {slug} {clone_rel}", flush=True)
                continue
            fix_full = _git(base_repo, "rev-parse", case["fix_sha"]).stdout.strip()
            rem_full = _git(base_repo, "rev-parse", case["rem_sha"]).stdout.strip()
            parent = _git(base_repo, "rev-parse", f"{fix_full}^").stdout.strip()
            since_ref = _git(base_repo, "rev-parse", f"{rem_full}^").stdout.strip()
            deleted = _deleted_lines(base_repo, fix_full, case["doc_path"])
            wt = _worktree_for(slug, base_repo, wt_root)
            worktrees[base_repo.name + "|" + slug] = wt
            pref = _git(
                base_repo, "diff", "-M", "--unified=0", "--no-color", since_ref, parent,
                timeout=180.0,
            )
            if pref.returncode != 0:
                print(f"  prefetch failed {slug} {fix_full[:10]}: {pref.stderr[:120]}", flush=True)
            co = subprocess.run(
                ["git", "-C", str(wt), "checkout", "-f", parent],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180,
            )
            if co.returncode != 0:
                print(f"  checkout failed {slug} {parent[:10]}: {co.stderr[:160]}", flush=True)
                continue
            subprocess.run(
                ["git", "-C", str(wt), "clean", "-fdq"],
                capture_output=True, check=False,
            )
            shutil.rmtree(wt / ".dockdesk", ignore_errors=True)

            t0 = time.perf_counter()
            proc = subprocess.run(
                [
                    sys.executable, "-m", "dockdesk", "check",
                    "-C", str(wt), "--since", since_ref,
                    "--no-baseline", "--format", "json", "--fail-on", "never",
                ],
                cwd=ROOT, env=run_env, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=180,
            )
            elapsed = time.perf_counter() - t0
            if proc.returncode not in (0, 1):
                print(
                    f"ERR {slug} {fix_full[:10]} rc={proc.returncode} "
                    f"{proc.stderr[:200]}",
                    flush=True,
                )
                continue
            payload = json.loads(proc.stdout)
            findings = payload.get("findings", [])
            hits = _hit(findings, case, deleted)
            rec = {
                "cid": case.get("cid") or f"FRESH{idx:03d}",
                "source": case.get("source", "fresh"),
                "repo": slug,
                "clone_rel": clone_rel,
                "kind": case.get("kind", "file_path"),
                "fix_sha": fix_full,
                "rem_sha": rem_full,
                "parent_sha": parent,
                "since_ref": since_ref,
                "doc_path": case["doc_path"],
                "tokens": case.get("tokens") or [case.get("token", "")],
                "deleted_lines": deleted,
                "external_url": bool(case.get("external_url")),
                "since_caught": bool(hits),
                "since_findings_total": len(findings),
                "since_seconds": round(elapsed, 2),
                "hits": hits,
            }
            results.append(rec)
            print(
                f"[{idx:03d}/{len(cases)}] {slug:30s} {rec['cid']:8s} "
                f"since={'YES' if hits else 'no ':3s} findings={len(findings):2d} "
                f"{elapsed:5.2f}s | {case['doc_path']}:{case.get('line', '?')} "
                f"{case.get('token', '')[:40]}",
                flush=True,
            )
    finally:
        for key, wt in worktrees.items():
            clone_rel = key.split("|", 1)[0]
            base_repo = ROOT / ".eval-cache" / clone_rel
            # clone_rel in worktree key is the repo dir name; use results to recover.
            if not (base_repo / ".git").exists():
                for case in cases:
                    rel = case.get("clone_rel") or _clone_rel_for(case["repo_slug"])
                    if rel and rel.split("/")[-1] == clone_rel:
                        base_repo = ROOT / ".eval-cache" / rel
                        break
            if (base_repo / ".git").exists():
                subprocess.run(
                    ["git", "-C", str(base_repo), "worktree", "remove", "--force", str(wt)],
                    capture_output=True,
                )
            shutil.rmtree(wt, ignore_errors=True)

    OUT_RESULTS.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    fresh = [r for r in results if r["source"] == "fresh" and not r["external_url"]]
    tuned = [r for r in results if r["source"] == "stage10_tuned" and not r["external_url"]]
    all_in = [r for r in results if not r["external_url"]]
    for label, group in (("fresh", fresh), ("tuned", tuned), ("all_in_scope", all_in)):
        n = len(group)
        k = sum(1 for r in group if r["since_caught"])
        if n:
            lo, hi = wilson(k, n)
            print(
                f"=== {label}: {k}/{n} = {k / n:.1%} (Wilson 95% {lo:.1%}-{hi:.1%}) ===",
                flush=True,
            )
    return 0


def wilson(k: int, n: int) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    z = 1.959963984540054
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    margin = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / denom
    return (max(0.0, centre - margin), min(1.0, centre + margin))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", choices=["mine", "run", "all"], default="all")
    parser.add_argument("--limit", type=int, default=1000)
    parser.add_argument("--per-repo", type=int, default=4)
    args = parser.parse_args()
    fresh: list[dict[str, Any]] = []
    if args.phase in ("mine", "all"):
        fresh = mine(args.limit, args.per_repo)
    else:
        fresh = json.loads(OUT_CASES.read_text(encoding="utf-8"))
    if args.phase in ("run", "all"):
        original = _load_original_cases()
        return run(original + fresh)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
