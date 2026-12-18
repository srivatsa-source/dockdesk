"""Post-gate Step 5a: fresh `--since` precision mining on >=150 commits / >=20 repos.

Read-only git analysis. Never imports, installs, builds, or runs target repo code.
Mines recent non-merge commits whose diff removes/renames a file, CLI flag, script,
env var, version constraint, or package manager/lockfile, then runs the frozen
diff-driven `dockdesk check --since <sha>^` at each commit and writes every finding
to `eval/human_review.csv` with blank user verdict plus agent-label columns.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".eval-cache"
OUT_COMMITS = ROOT / "eval" / "postgate_since_fresh_commits.json"
OUT_SUMMARY = ROOT / "eval" / "postgate_since_fresh_summary.json"
OUT_CSV = ROOT / "eval" / "human_review.csv"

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

KEY_RE = re.compile(
    r"(remove|removed|drop|rename|renamed|delete|deleted|deprecat|replace|"
    r"migrat|cleanup|clean up|no longer|retire)",
    re.I,
)
MANIFEST_NAMES = {
    "package.json", "pyproject.toml", "makefile", "gnumakefile", "justfile",
    "cargo.toml", "go.mod", ".nvmrc", ".python-version", "setup.cfg", "setup.py",
}
CODE_EXTS = {
    ".py", ".pyi", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts",
    ".go", ".rs", ".rb", ".sh", ".bash", ".zsh", ".php", ".java", ".kt", ".swift",
    ".cs", ".lua", ".pl", ".ex", ".exs", ".scala", ".vue", ".svelte",
}
DOC_EXTS = {".md", ".mdx", ".rst", ".txt", ".mdc"}


def _git(repo: Path, *args: str, timeout: float = 120.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-c", "core.quotepath=false", "-C", str(repo), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=timeout, check=False,
    )


def _load_prior_shas() -> set[str]:
    seen: set[str] = set()
    for name in ("stage10_since_commits_all.json", "stage10_since_commits.json"):
        p = ROOT / "eval" / name
        if p.is_file():
            try:
                for item in json.loads(p.read_text(encoding="utf-8")):
                    if isinstance(item, dict) and item.get("sha"):
                        seen.add(str(item["sha"]))
            except Exception:
                pass
    return seen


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


def _is_test(path: str) -> bool:
    low = path.lower()
    parts = low.split("/")
    if any(
        seg in {"test", "tests", "__tests__", "spec", "specs", "fixtures"}
        for seg in parts[:-1]
    ):
        return True
    name = parts[-1]
    return name.startswith("test_") or ".test." in name or ".spec." in name


def _is_code(path: str) -> bool:
    return Path(path).suffix.lower() in CODE_EXTS and not _is_doc(path) and not _is_test(path)


def _cheap_category(commit: dict[str, Any]) -> list[str]:
    cats: set[str] = set()
    files = commit["files"]
    if any(st == "D" for st, _p in files):
        cats.add("file_delete")
    if any(Path(p).name.lower() in MANIFEST_NAMES for _st, p in files):
        cats.add("manifest")
    if KEY_RE.search(commit["subject"]) and any(_is_code(p) for _st, p in files):
        cats.add("code_kw")
    return sorted(cats)


def _git_show(repo: Path, spec: str) -> str | None:
    proc = _git(repo, "show", spec, timeout=60.0)
    return proc.stdout if proc.returncode == 0 else None


def _confirm_removals(repo: Path, sha: str, files: list[tuple[str, str]]) -> list[str]:
    """Return removal categories confirmed from the actual commit diff."""
    from dockdesk.diff_since import (
        _extract_runtime_constraints,
        _load_json_scripts,
        _load_toml_scripts,
        _package_manager_from_text,
        _parse_just_targets,
        _parse_make_targets,
    )

    cats: set[str] = set()
    if any(st == "D" for st, _p in files):
        cats.add("path")
    relevant = [
        p for st, p in files
        if st != "D" and (
            _is_code(p) or Path(p).name.lower() in MANIFEST_NAMES
        )
    ]
    if not relevant:
        return sorted(cats)
    diff = _git(
        repo, "diff", "-M", "--unified=0", "--no-color", f"{sha}^", sha, "--", *relevant
    )
    if diff.returncode != 0:
        return sorted(cats)
    removed_flags: set[str] = set()
    added_flags: set[str] = set()
    removed_env: set[str] = set()
    added_env: set[str] = set()
    flag_re = re.compile(r"(?<![A-Za-z0-9_-])--[A-Za-z][A-Za-z0-9_-]*")
    env_res = (
        re.compile(r"\bos\.environ(?:\.get)?\s*[\[(]\s*['\"]([A-Z][A-Z0-9_]{2,})['\"]"),
        re.compile(r"\bos\.getenv\s*\(\s*['\"]([A-Z][A-Z0-9_]{2,})['\"]"),
        re.compile(r"\bprocess\.env\.([A-Za-z_][A-Za-z0-9_]*)"),
        re.compile(r"\bprocess\.env\s*\[\s*['\"]([A-Za-z_][A-Za-z0-9_]*)['\"]\s*\]"),
        re.compile(r"\bimport\.meta\.env\.([A-Za-z_][A-Za-z0-9_]*)"),
        re.compile(r"\bDeno\.env\.get\s*\(\s*['\"]([A-Za-z_][A-Za-z0-9_]*)['\"]"),
        re.compile(r"\bENV\s*\[\s*['\"]([A-Z][A-Z0-9_]{2,})['\"]\s*\]"),
    )
    current_is_code = False
    for raw in diff.stdout.splitlines():
        if raw.startswith("diff --git "):
            cur = raw.split(" b/", 1)[-1]
            current_is_code = _is_code(cur)
            continue
        if not current_is_code:
            continue
        if raw.startswith("-") and not raw.startswith("---"):
            text = raw[1:]
            removed_flags.update(m.group(0) for m in flag_re.finditer(text))
            for pat in env_res:
                removed_env.update(m.group(1) for m in pat.finditer(text))
        elif raw.startswith("+") and not raw.startswith("+++"):
            text = raw[1:]
            added_flags.update(m.group(0) for m in flag_re.finditer(text))
            for pat in env_res:
                added_env.update(m.group(1) for m in pat.finditer(text))
    if removed_flags - added_flags:
        cats.add("flag")
    if removed_env - added_env:
        cats.add("env")

    for st, path in files:
        name = Path(path).name
        lower = name.lower()
        if lower not in {"package.json", "pyproject.toml", "makefile", "gnumakefile", "justfile"}:
            continue
        if st == "D":
            continue
        old_text = _git_show(repo, f"{sha}^:{path}")
        new_text = _git_show(repo, f"{sha}:{path}")
        if old_text is None or new_text is None:
            continue
        if lower == "package.json":
            old_s = _load_json_scripts(old_text)
            new_s = _load_json_scripts(new_text)
            if set(old_s) - set(new_s):
                cats.add("script")
            old_pm = _package_manager_from_text(old_text)
            new_pm = _package_manager_from_text(new_text)
            if old_pm and new_pm and old_pm != new_pm:
                cats.add("manager")
        elif lower == "pyproject.toml":
            old_s = _load_toml_scripts(old_text)
            new_s = _load_toml_scripts(new_text)
            if set(old_s) - set(new_s):
                cats.add("script")
        elif lower == "justfile":
            if set(_parse_just_targets(old_text)) - set(_parse_just_targets(new_text)):
                cats.add("script")
        else:
            if set(_parse_make_targets(old_text)) - set(_parse_make_targets(new_text)):
                cats.add("script")
        old_rt = _extract_runtime_constraints(path, old_text)
        new_rt = _extract_runtime_constraints(path, new_text)
        for rt, oc in old_rt.items():
            nc = new_rt.get(rt)
            if nc and nc.constraint != oc.constraint:
                cats.add("version")
    return sorted(cats)


def mine(limit: int, quota: int) -> list[dict[str, Any]]:
    prior = _load_prior_shas()
    selected: list[dict[str, Any]] = []
    for slug, rel in REPOS.items():
        repo = ROOT / rel
        if not (repo / ".git").exists():
            print(f"SKIP missing clone {slug} {repo}", flush=True)
            continue
        commits = _scan_commits(repo, limit)
        # Exclude already-used Stage 10 precision commits and pure doc-only commits.
        pool: list[tuple[dict[str, Any], list[str]]] = []
        for c in commits:
            if c["sha"] in prior:
                continue
            cats = _cheap_category(c)
            if not cats:
                continue
            if all(_is_doc(p) for _st, p in c["files"]):
                continue
            pool.append((c, cats))
        chosen: list[dict[str, Any]] = []
        confirmed_counts: dict[str, int] = {}
        d_pool = [(c, cheap) for c, cheap in pool if "file_delete" in cheap]
        other_pool = [(c, cheap) for c, cheap in pool if "file_delete" not in cheap]
        diverse = {
            "httpie/cli", "openai/openai-agents-python", "pydantic/pydantic-ai",
            "simonw/llm", "sst/opencode", "pallets/click",
        }
        if slug in diverse:
            path_slots = min(len(d_pool), max(3, quota - 3))
        else:
            path_slots = min(len(d_pool), quota)

        def _add(
            c: dict[str, Any],
            conf: list[str],
            chosen: list[dict[str, Any]] = chosen,
            slug: str = slug,
            rel: str = rel,
            confirmed_counts: dict[str, int] = confirmed_counts,
        ) -> None:
            chosen.append({
                "repo": slug,
                "clone_rel": rel,
                "sha": c["sha"],
                "subject": c["subject"],
                "files": [p for _st, p in c["files"]][:20],
                "cheap": _cheap_category(c),
                "categories": conf,
            })
            for x in conf:
                confirmed_counts[x] = confirmed_counts.get(x, 0) + 1

        # File deletions/renames are confirmed directly by name-status (no blob fetch).
        for c, _cheap in d_pool[:path_slots]:
            _add(c, ["path"])

        # Fill remaining slots with confirmed flag/env/script/version/manager removals.
        for c, _cheap in other_pool:
            if len(chosen) >= quota:
                break
            conf = _confirm_removals(repo, c["sha"], c["files"])
            if not conf:
                continue
            _add(c, conf)

        # Top up with remaining confirmed file deletions when needed.
        for c, _cheap in d_pool[path_slots:]:
            if len(chosen) >= quota:
                break
            _add(c, ["path"])
        selected.extend(chosen)
        print(
            f"MINE {slug:35s} scanned={len(commits):4d} pool={len(pool):4d} "
            f"chosen={len(chosen):2d} cats={confirmed_counts}",
            flush=True,
        )
    OUT_COMMITS.write_text(json.dumps(selected, indent=2) + "\n", encoding="utf-8")
    print(
        f"\nTOTAL selected={len(selected)} "
        f"across repos={len({x['repo'] for x in selected})}",
        flush=True,
    )
    return selected


def _worktree_for(slug: str, base_repo: Path, wt_root: Path) -> Path:
    wt = wt_root / ("fresh_" + slug.replace("/", "__"))
    if (wt / ".git").exists():
        return wt
    for attempt in range(2):
        if wt.exists():
            subprocess.run(
                ["git", "-C", str(base_repo), "worktree", "remove", "--force", str(wt)],
                capture_output=True,
            )
            subprocess.run(
                ["git", "-C", str(base_repo), "worktree", "prune"],
                capture_output=True,
            )
            shutil.rmtree(wt, ignore_errors=True)
        wt_root.mkdir(parents=True, exist_ok=True)
        try:
            proc = subprocess.run(
                [
                    "git", "-C", str(base_repo), "worktree", "add",
                    "--detach", "--force", str(wt), "HEAD",
                ],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=300,
            )
        except subprocess.TimeoutExpired:
            print(f"  worktree add timeout for {slug} (attempt {attempt + 1})", flush=True)
            continue
        if proc.returncode == 0 and (wt / ".git").exists():
            return wt
        print(
            f"  worktree add failed for {slug} (attempt {attempt + 1}): "
            f"{proc.stderr[:160]}",
            flush=True,
        )
    raise RuntimeError(f"worktree add failed for {slug}")


def _doc_line(wt: Path, doc_path: str, line_no: int) -> str:
    target = wt / doc_path
    if not target.is_file() or line_no <= 0:
        return ""
    try:
        lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return lines[line_no - 1].strip() if line_no <= len(lines) else ""


def _diff_line_text(base_repo: Path, sha: str, diff_file: str, diff_line: int) -> str:
    for spec in (f"{sha}^:{diff_file}", f"{sha}:{diff_file}"):
        proc = _git(base_repo, "show", spec, timeout=30.0)
        if proc.returncode == 0:
            lines = proc.stdout.splitlines()
            if 1 <= diff_line <= len(lines):
                return lines[diff_line - 1].strip()
    return ""


def _parse_diff_ref(message: str) -> tuple[str, int]:
    m = re.search(r"\((?:diff )?([^()]+):(\d+)\)", message or "")
    if not m:
        return "", 0
    return m.group(1), int(m.group(2))


def run(selected: list[dict[str, Any]], limit_repos: int | None = None) -> int:
    wt_root = CACHE / "postgate-worktrees"
    progress_path = CACHE / "postgate_since_progress.jsonl"
    run_env = dict(os.environ)
    run_env["GIT_NO_LAZY_FETCH"] = "1"
    summary: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    worktrees: dict[str, Path] = {}
    repos_done: list[str] = []
    done: dict[str, dict[str, Any]] = {}
    if progress_path.is_file():
        for raw in progress_path.read_text(encoding="utf-8").splitlines():
            if not raw.strip():
                continue
            try:
                rec = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if rec.get("sha"):
                done[rec["sha"]] = rec
    progress_fh = progress_path.open("a", encoding="utf-8")

    def _emit(summary_rec: dict[str, Any], row_list: list[dict[str, Any]]) -> None:
        summary.append(summary_rec)
        rows.extend(row_list)
        progress_fh.write(json.dumps({
            "sha": summary_rec.get("sha"),
            "summary": summary_rec,
            "rows": row_list,
        }, ensure_ascii=False) + "\n")
        progress_fh.flush()

    try:
        for idx, item in enumerate(selected, 1):
            slug = item["repo"]
            if (
                limit_repos is not None
                and slug not in repos_done
                and len(repos_done) >= limit_repos
            ):
                continue
            if slug not in repos_done:
                repos_done.append(slug)
            base_repo = ROOT / item["clone_rel"]
            sha = item["sha"]
            if sha in done:
                rec = done[sha]
                summary.append(rec["summary"])
                rows.extend(rec.get("rows", []))
                continue
            try:
                wt = _worktree_for(slug, base_repo, wt_root)
            except Exception as exc:
                print(
                    f"[{idx:03d}/{len(selected)}] WORKTREE ERR {slug}: {str(exc)[:160]}",
                    flush=True,
                )
                _emit({
                    "repo": slug, "sha": sha, "subject": item["subject"],
                    "categories": item["categories"], "elapsed_s": 0.0,
                    "findings_count": -1, "error": f"worktree: {exc}"[:300],
                }, [])
                continue
            worktrees[slug] = wt

            # Fetch/prefetch old+new blobs for the commit diff before running with lazy-fetch off.
            try:
                pref = _git(
                    base_repo, "diff", "-M", "--unified=0", "--no-color",
                    f"{sha}^", sha, timeout=180.0,
                )
                if pref.returncode != 0:
                    print(
                        f"  prefetch diff failed {slug}@{sha[:10]}: {pref.stderr[:120]}",
                        flush=True,
                    )
                co = subprocess.run(
                    ["git", "-C", str(wt), "checkout", "-f", sha],
                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                    timeout=180,
                )
            except subprocess.TimeoutExpired:
                print(f"[{idx:03d}/{len(selected)}] GIT TIMEOUT {slug}@{sha[:10]}", flush=True)
                _emit({
                    "repo": slug, "sha": sha, "subject": item["subject"],
                    "categories": item["categories"], "elapsed_s": 0.0,
                    "findings_count": -1, "error": "git timeout",
                }, [])
                continue
            if co.returncode != 0:
                print(f"  checkout failed {slug}@{sha[:10]}: {co.stderr[:160]}", flush=True)
                _emit({
                    "repo": slug, "sha": sha, "subject": item["subject"],
                    "categories": item["categories"], "elapsed_s": 0.0,
                    "findings_count": -1, "error": "checkout failed",
                }, [])
                continue
            subprocess.run(
                ["git", "-C", str(wt), "clean", "-fdq"], capture_output=True, check=False
            )
            shutil.rmtree(wt / ".dockdesk", ignore_errors=True)

            t0 = time.perf_counter()
            try:
                proc = subprocess.run(
                    [
                        sys.executable, "-m", "dockdesk", "check",
                        "-C", str(wt), "--since", f"{sha}^",
                        "--no-baseline", "--format", "json", "--fail-on", "never",
                    ],
                    cwd=ROOT, env=run_env, capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=180,
                )
            except subprocess.TimeoutExpired:
                print(f"[{idx:03d}/{len(selected)}] CHECK TIMEOUT {slug}@{sha[:10]}", flush=True)
                _emit({
                    "repo": slug, "sha": sha, "subject": item["subject"],
                    "categories": item["categories"], "elapsed_s": 180.0,
                    "findings_count": -1, "error": "check timeout",
                }, [])
                continue
            elapsed = time.perf_counter() - t0
            if proc.returncode not in (0, 1):
                print(
                    f"[{idx:03d}/{len(selected)}] ERR {slug}@{sha[:10]} rc={proc.returncode} "
                    f"{proc.stderr[:200]}",
                    flush=True,
                )
                _emit({
                    "repo": slug, "sha": sha, "subject": item["subject"],
                    "categories": item["categories"], "elapsed_s": round(elapsed, 2),
                    "findings_count": -1, "error": proc.stderr[:300],
                }, [])
                continue
            try:
                payload = json.loads(proc.stdout)
            except json.JSONDecodeError:
                print(f"[{idx:03d}] JSON error {slug}@{sha[:10]} {proc.stdout[:120]!r}", flush=True)
                continue
            findings = payload.get("findings", [])
            new_rows: list[dict[str, Any]] = []
            safe_subject = (
                item["subject"].encode("ascii", "replace").decode("ascii")[:48]
            )
            print(
                f"[{idx:03d}/{len(selected)}] {slug:32s} {sha[:10]} "
                f"cats={','.join(item['categories']):22s} findings={len(findings):2d} "
                f"{elapsed:5.2f}s | {safe_subject}",
                flush=True,
            )
            for f in findings:
                msg = f.get("message", "")
                diff_file, diff_line = _parse_diff_ref(msg)
                line_no = int(f.get("line_start") or 0)
                ev = "; ".join(
                    f"{e['file']}:{e['line']}" if isinstance(e, dict) else f"{e[0]}:{e[1]}"
                    for e in (f.get("evidence") or [])
                )
                if not diff_file:
                    ev_parts = ev.split(";")[0].strip().rsplit(":", 1)
                    if len(ev_parts) == 2 and ev_parts[1].isdigit():
                        diff_file, diff_line = ev_parts[0], int(ev_parts[1])
                new_rows.append({
                    "repo": slug,
                    "sha": sha[:12],
                    "subject": item["subject"],
                    "categories": ",".join(item["categories"]),
                    "doc_path": f.get("doc_path", ""),
                    "line": line_no,
                    "kind": f.get("kind", ""),
                    "severity": f.get("severity", ""),
                    "condition": f.get("condition", ""),
                    "raw_text": f.get("raw_text", ""),
                    "normalized": f.get("normalized", ""),
                    "message": msg,
                    "diff_file": diff_file,
                    "diff_line": diff_line,
                    "diff_line_text": _diff_line_text(base_repo, sha, diff_file, diff_line),
                    "doc_line_text": _doc_line(wt, f.get("doc_path", ""), line_no),
                    "evidence": ev,
                    "suggestion": json.dumps(f.get("suggestion")) if f.get("suggestion") else "",
                    "verdict": "",
                    "agent_label": "",
                    "agent_confidence": "",
                    "agent_notes": "",
                })
            _emit({
                "repo": slug, "sha": sha, "subject": item["subject"],
                "categories": item["categories"], "elapsed_s": round(elapsed, 2),
                "findings_count": len(findings),
                "doc_files_scanned": payload.get("summary", {}).get("doc_files", 0),
            }, new_rows)

    finally:
        progress_fh.close()

    OUT_SUMMARY.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    fieldnames = [
        "repo", "sha", "subject", "categories", "doc_path", "line", "kind", "severity",
        "condition", "raw_text", "normalized", "message", "diff_file", "diff_line",
        "diff_line_text", "doc_line_text", "evidence", "suggestion", "verdict",
        "agent_label", "agent_confidence", "agent_notes",
    ]
    with OUT_CSV.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    total = len(rows)
    nonzero = sum(1 for s in summary if s.get("findings_count", 0) > 0)
    print(
        f"\n=== SUMMARY: commits={len(summary)} repos={len({s['repo'] for s in summary})} "
        f"nonzero_commits={nonzero} findings={total} ===",
        flush=True,
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", choices=["mine", "run", "all"], default="all")
    parser.add_argument("--limit", type=int, default=1200)
    parser.add_argument("--quota", type=int, default=8)
    parser.add_argument("--repos-limit", type=int, default=None)
    args = parser.parse_args()
    if args.phase in ("mine", "all"):
        selected = mine(args.limit, args.quota)
    else:
        selected = json.loads(OUT_COMMITS.read_text(encoding="utf-8"))
    if args.phase in ("run", "all"):
        return run(selected, args.repos_limit)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
