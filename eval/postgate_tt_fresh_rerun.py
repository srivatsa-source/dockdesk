"""Run frozen post-gate `--since` on independently audited fresh recall cases.

Fresh cases are in `eval/postgate_tt_fresh_verified.json`; the original Stage 10
TT01-TT15 cases are TUNED and read from `eval/postgate_tt_tuned_results.json`.
External-URL cases are reported separately and excluded from in-scope recall.
"""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".eval-cache"
CASES_JSON = ROOT / "eval" / "postgate_tt_fresh_verified.json"
TUNED_JSON = ROOT / "eval" / "postgate_tt_tuned_results.json"
OUT_JSON = ROOT / "eval" / "postgate_tt_fresh_results.json"
EXTERNAL_TUNED = {"TT04", "TT10", "TT15"}


def _git(cwd: Path, *args: str, timeout: float = 180.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-c", "core.quotepath=false", "-C", str(cwd), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=timeout, check=False,
    )


def _deleted_lines(repo: Path, fix_sha: str, doc_path: str) -> list[int]:
    diff = _git(repo, "show", "-U0", "--format=", fix_sha, "--", doc_path)
    lines: list[int] = []
    for raw in diff.stdout.splitlines():
        if not raw.startswith("@@ "):
            continue
        old_spec = raw.split(" ", 3)[1][1:]
        if "," in old_spec:
            s, c = old_spec.split(",", 1)
            start, count = int(s), int(c)
        else:
            start, count = int(old_spec), 1
        if count > 0:
            lines.extend(range(start, start + count))
    return lines


def wilson(k: int, n: int) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    z = 1.959963984540054
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    margin = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / denom
    return (max(0.0, centre - margin), min(1.0, centre + margin))


def _hits(
    findings: list[dict[str, Any]], case: dict[str, Any], deleted: list[int]
) -> list[dict[str, Any]]:
    tokens = [t for t in case.get("tokens", []) if t]
    out: list[dict[str, Any]] = []
    for f in findings:
        if (f.get("doc_path") or "").replace("\\", "/") != case["doc_path"]:
            continue
        blob = f"{f.get('raw_text', '')} {f.get('normalized', '')} {f.get('message', '')}".lower()
        if f.get("line_start") in deleted or any(t.lower() in blob for t in tokens):
            out.append(f)
    return out


def main() -> int:
    cases: list[dict[str, Any]] = json.loads(CASES_JSON.read_text(encoding="utf-8"))
    tuned: list[dict[str, Any]] = json.loads(TUNED_JSON.read_text(encoding="utf-8"))
    wt_root = CACHE / "tt-fresh-worktrees"
    wt_root.mkdir(parents=True, exist_ok=True)
    run_env = dict(os.environ)
    run_env["GIT_NO_LAZY_FETCH"] = "1"
    worktrees: dict[str, Path] = {}
    results: list[dict[str, Any]] = []
    try:
        for case in cases:
            slug = case["repo_slug"]
            base_repo = ROOT / case["clone_rel"]
            if not (base_repo / ".git").exists():
                print(f"SKIP missing clone {slug} {case['clone_rel']}", flush=True)
                continue
            fix_full = _git(base_repo, "rev-parse", case["fix_sha"]).stdout.strip()
            rem_full = _git(base_repo, "rev-parse", case["rem_sha"]).stdout.strip()
            parent = _git(base_repo, "rev-parse", f"{fix_full}^").stdout.strip()
            since_ref = _git(base_repo, "rev-parse", f"{rem_full}^").stdout.strip()
            anc = _git(base_repo, "merge-base", "--is-ancestor", rem_full, parent)
            if anc.returncode != 0:
                print(f"SKIP {case['cid']} removal not ancestor of doc parent", flush=True)
                continue
            deleted = _deleted_lines(base_repo, fix_full, case["doc_path"])
            if case.get("line") is not None and case["line"] not in deleted:
                # Parent line should be part of the doc-fix commit hunk.
                deleted = sorted(set(deleted + [case["line"]]))
            repo_key = str(base_repo)
            wt = worktrees.get(repo_key)
            if wt is None:
                wt = wt_root / ("fresh_" + slug.replace("/", "__"))
                if wt.exists():
                    subprocess.run(
                        ["git", "-C", str(base_repo), "worktree", "remove", "--force", str(wt)],
                        capture_output=True,
                    )
                    shutil.rmtree(wt, ignore_errors=True)
                add = subprocess.run(
                    [
                        "git", "-C", str(base_repo), "worktree", "add",
                        "--detach", "--force", str(wt), "HEAD",
                    ],
                    capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240,
                )
                if add.returncode != 0:
                    print(f"ERR worktree add {slug}: {add.stderr[:200]}", flush=True)
                    continue
                worktrees[repo_key] = wt
            co = subprocess.run(
                ["git", "-C", str(wt), "checkout", "-f", "--detach", parent],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180,
            )
            if co.returncode != 0:
                print(f"ERR checkout {case['cid']} {slug}: {co.stderr[:200]}", flush=True)
                continue
            subprocess.run(
                ["git", "-C", str(wt), "clean", "-fdq"], capture_output=True, check=False
            )
            shutil.rmtree(wt / ".dockdesk", ignore_errors=True)

            t0 = time.perf_counter()
            proc = subprocess.run(
                [
                    sys.executable, "-m", "dockdesk", "check", "-C", str(wt),
                    "--since", since_ref, "--no-baseline", "--format", "json",
                    "--fail-on", "never",
                ],
                cwd=ROOT, env=run_env, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=180,
            )
            elapsed = time.perf_counter() - t0
            if proc.returncode not in (0, 1):
                print(
                    f"ERR {case['cid']} {slug} rc={proc.returncode} {proc.stderr[:200]}",
                    flush=True,
                )
                continue
            findings = json.loads(proc.stdout).get("findings", [])
            hit_list = _hits(findings, case, deleted)
            rec = {
                "cid": case["cid"],
                "source": "fresh_postgate",
                "repo": slug,
                "kind": case["kind"],
                "fix_sha": fix_full,
                "rem_sha": rem_full,
                "parent_sha": parent,
                "since_ref": since_ref,
                "doc_path": case["doc_path"],
                "line": case["line"],
                "tokens": case["tokens"],
                "deleted_lines": deleted,
                "external_url": bool(case.get("external_url")),
                "since_caught": bool(hit_list),
                "since_findings_total": len(findings),
                "since_seconds": round(elapsed, 2),
                "hits": hit_list,
            }
            results.append(rec)
            print(
                f"{case['cid']} {slug:34s} since={'YES' if hit_list else 'no ':3s} "
                f"findings={len(findings):2d} {elapsed:5.2f}s | {case['doc_path']}:{case['line']}",
                flush=True,
            )
    finally:
        for base_key, wt in worktrees.items():
            base_repo = Path(base_key)
            if (base_repo / ".git").exists():
                subprocess.run(
                    ["git", "-C", str(base_repo), "worktree", "remove", "--force", str(wt)],
                    capture_output=True,
                )
            shutil.rmtree(wt, ignore_errors=True)

    OUT_JSON.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    fresh_in = [r for r in results if not r["external_url"]]
    tuned_in = [r for r in tuned if not r["external_url"] and r.get("cid") not in EXTERNAL_TUNED]
    combined = fresh_in + tuned_in
    groups = (
        ("fresh_in_scope", fresh_in),
        ("tuned_in_scope", tuned_in),
        ("combined_in_scope", combined),
        ("fresh_all", results),
        ("tuned_all", tuned),
    )
    for label, group in groups:
        n = len(group)
        k = sum(1 for r in group if r.get("since_caught"))
        lo, hi = wilson(k, n)
        print(
            f"=== {label}: {k}/{n} = {k / n:.1%} "
            f"(Wilson 95% {lo:.1%}-{hi:.1%}) ==="
            if n else f"=== {label}: n=0 ===",
            flush=True,
        )
    print("External-URL excluded tuned cases:", sorted(EXTERNAL_TUNED), flush=True)
    print(
        "Fresh external-URL cases in verified set:",
        sorted(r["cid"] for r in results if r["external_url"]),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
