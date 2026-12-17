"""Stage 10 Gate Step 7: `--since` precision measurement across 42 ordinary commits.

Runs `dockdesk check --since <commit>^ --no-baseline --format json --fail-on never`
across 42 ordinary code/manifest/CI commits (7 each across 6 pinned partial clones)
with strictly untuned rules. Captures every emitted finding plus the exact doc line
at `<commit>` into `eval/stage10_since_precision.csv` for TP/FP labeling.
"""

from __future__ import annotations

import csv
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".eval-cache"
COMMITS_JSON = ROOT / "eval" / "stage10_since_commits.json"
OUT_CSV = ROOT / "eval" / "stage10_since_precision.csv"
OUT_JSON = ROOT / "eval" / "stage10_since_precision_summary.json"


def _doc_line(wt: Path, doc_path: str, line_no: int) -> str:
    target = wt / doc_path
    if not target.is_file() or line_no <= 0:
        return ""
    lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
    if line_no > len(lines):
        return ""
    return lines[line_no - 1].strip()


def _infer_condition(finding: dict[str, Any]) -> str:
    msg = (finding.get("message") or "").lower()
    kind = finding.get("kind") or ""
    if kind == "agent_file":
        if "changed" in msg or "last modified" in msg:
            return "agent_staleness"
        if "lockfile" in msg or "package manager" in msg:
            return "agent_lockfile"
        return "agent_other"
    if kind == "link":
        if "#" in msg or "heading" in msg or "anchor" in msg:
            return "link_anchor"
        return "link_target"
    if kind == "version":
        return "version_mismatch"
    if kind == "cli_command":
        return "cli_command"
    if kind == "cli_flag":
        return "cli_flag"
    if kind == "file_path":
        return "file_path"
    if kind == "env_var":
        return "env_var"
    if kind == "config_key":
        return "config_key"
    return kind


def main() -> int:
    commits: list[dict[str, Any]] = json.loads(COMMITS_JSON.read_text(encoding="utf-8"))
    wt_root = CACHE / "tt-worktrees"
    wt_root.mkdir(parents=True, exist_ok=True)

    run_env = dict(os.environ)
    run_env["GIT_NO_LAZY_FETCH"] = "1"

    worktrees: dict[str, Path] = {}
    summary: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []

    try:
        for idx, item in enumerate(commits, 1):
            repo_slug = item["repo"]
            clone_rel = item["clone_rel"]
            sha = item["sha"]
            subj = item["subject"]
            base_repo = CACHE / clone_rel

            wt = worktrees.get(clone_rel)
            if wt is None:
                wt = wt_root / ("prec_" + repo_slug.replace("/", "__"))
                if wt.exists():
                    subprocess.run(
                        ["git", "-C", str(base_repo), "worktree", "remove", "--force", str(wt)],
                        capture_output=True,
                    )
                    shutil.rmtree(wt, ignore_errors=True)
                subprocess.run(
                    [
                        "git", "-C", str(base_repo),
                        "worktree", "add", "--detach", "--force", str(wt), sha,
                    ],
                    capture_output=True,
                    check=True,
                    timeout=180,
                )
                worktrees[clone_rel] = wt
            else:
                subprocess.run(
                    ["git", "-C", str(wt), "checkout", "-f", sha],
                    capture_output=True,
                    check=True,
                    timeout=120,
                )
                subprocess.run(
                    ["git", "-C", str(wt), "clean", "-fdq"],
                    capture_output=True,
                    check=True,
                )

            shutil.rmtree(wt / ".dockdesk", ignore_errors=True)

            t0 = time.perf_counter()
            proc = subprocess.run(
                [
                    sys.executable, "-m", "dockdesk", "check",
                    "-C", str(wt), "--since", f"{sha}^",
                    "--no-baseline", "--format", "json", "--fail-on", "never",
                ],
                cwd=ROOT, env=run_env, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=180,
            )
            elapsed = time.perf_counter() - t0
            if proc.returncode not in (0, 1):
                raise RuntimeError(f"{repo_slug}@{sha[:10]} failed: {proc.stderr[:300]}")

            payload = json.loads(proc.stdout)
            findings = payload.get("findings", [])
            summary.append({
                "idx": idx,
                "repo": repo_slug,
                "sha": sha,
                "subject": subj,
                "elapsed_s": round(elapsed, 2),
                "findings_count": len(findings),
                "doc_files_scanned": payload.get("doc_files_scanned", 0),
                "claims_extracted": payload.get("claims_extracted", 0),
            })
            print(
                f"[{idx:02d}/{len(commits)}] {repo_slug:28s} {sha[:10]} | "
                f"findings={len(findings):3d} | {elapsed:5.2f}s | {subj[:50]}",
                flush=True,
            )
            for f in findings:
                ev = "; ".join(
                    f"{e['file']}:{e['line']}" if isinstance(e, dict) else f"{e[0]}:{e[1]}"
                    for e in (f.get("evidence") or [])
                )
                line_no = int(f.get("line_start") or 0)
                rows.append({
                    "repo": repo_slug,
                    "sha": sha[:12],
                    "subject": subj,
                    "doc_path": f.get("doc_path", ""),
                    "line": line_no,
                    "kind": f.get("kind", ""),
                    "severity": f.get("severity", ""),
                    "condition": _infer_condition(f),
                    "raw_text": f.get("raw_text", ""),
                    "normalized": f.get("normalized", ""),
                    "message": f.get("message", ""),
                    "evidence": ev,
                    "suggestion": f.get("suggestion") or "",
                    "doc_line_text": _doc_line(wt, f.get("doc_path", ""), line_no),
                    "verdict": "",
                    "confidence": "",
                    "notes": "",
                })
    finally:
        for clone_rel, wt in worktrees.items():
            base_repo = CACHE / clone_rel
            subprocess.run(
                ["git", "-C", str(base_repo), "worktree", "remove", "--force", str(wt)],
                capture_output=True,
            )
            shutil.rmtree(wt, ignore_errors=True)

    OUT_JSON.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    fieldnames = [
        "repo", "sha", "subject", "doc_path", "line", "kind", "severity", "condition",
        "raw_text", "normalized", "message", "evidence", "suggestion", "doc_line_text",
        "verdict", "confidence", "notes",
    ]
    with OUT_CSV.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    total_f = len(rows)
    nonzero = sum(1 for s in summary if s["findings_count"] > 0)
    print(
        f"\n=== SUMMARY: {len(commits)} commits, {nonzero} with findings, "
        f"{total_f} total --since findings ===",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
