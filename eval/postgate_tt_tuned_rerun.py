"""Rerun the original Stage 10 TT01-TT15 cases under the frozen post-gate ruleset.

These 15 cases are TUNED (they informed earlier fixes), so they are reported
separately from fresh recall. External-URL cases are run and listed but excluded
from in-scope recall.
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
OUT_JSON = ROOT / "eval" / "postgate_tt_tuned_results.json"
OLD_JSON = ROOT / "eval" / "stage10_tt_since_results.json"
EXTERNAL = {"TT04", "TT10", "TT15"}


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(cwd), *args], capture_output=True, text=True,
        encoding="utf-8", errors="replace", check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout


def _deleted_lines(repo: Path, fix_sha: str, doc_path: str) -> list[int]:
    diff = _git(repo, "show", "-U0", fix_sha, "--", doc_path)
    lines: list[int] = []
    for raw in diff.splitlines():
        if raw.startswith("@@ "):
            old_spec = raw.split(" ", 3)[1][1:]
            parts = old_spec.split(",", 1)
            start = int(parts[0])
            count = int(parts[1]) if len(parts) == 2 else 1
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


def main() -> int:
    old = json.loads(OLD_JSON.read_text(encoding="utf-8"))
    wt_root = CACHE / "tt-postgate-tuned-worktrees"
    wt_root.mkdir(parents=True, exist_ok=True)
    run_env = dict(os.environ)
    run_env["GIT_NO_LAZY_FETCH"] = "1"
    worktrees: dict[str, Path] = {}
    results: list[dict[str, Any]] = []
    try:
        for rec in old:
            cid = rec["cid"]
            slug = rec["repo"]
            clone_rel = rec.get("clone_rel") or {
                "httpie/cli": "tt-httpie",
                "pallets/click": "tt-click",
                "psf/black": "tt-black",
                "openai/openai-agents-python": "timetravel/openai__openai-agents-python",
                "pydantic/pydantic-ai": "timetravel/pydantic__pydantic-ai",
                "vercel/ai": "timetravel/vercel__ai",
            }[slug]
            base_repo = CACHE / clone_rel
            fix_full = _git(base_repo, "rev-parse", rec["fix_sha"]).strip()
            rem_full = _git(base_repo, "rev-parse", rec["rem_sha"]).strip()
            parent = _git(base_repo, "rev-parse", f"{fix_full}^").strip()
            since_ref = _git(base_repo, "rev-parse", f"{rem_full}^").strip()
            deleted = _deleted_lines(base_repo, fix_full, rec["doc_path"])
            wt = worktrees.get(clone_rel)
            if wt is None:
                wt = wt_root / ("tuned_" + slug.replace("/", "__"))
                if wt.exists():
                    subprocess.run(
                        ["git", "-C", str(base_repo), "worktree", "remove", "--force", str(wt)],
                        capture_output=True,
                    )
                    shutil.rmtree(wt, ignore_errors=True)
                subprocess.run(
                    [
                        "git", "-C", str(base_repo), "worktree", "add",
                        "--detach", "--force", str(wt), parent,
                    ],
                    capture_output=True, check=True, timeout=240,
                )
                worktrees[clone_rel] = wt
            else:
                subprocess.run(
                    ["git", "-C", str(wt), "checkout", "-f", parent],
                    capture_output=True, check=True, timeout=180,
                )
                subprocess.run(
                    ["git", "-C", str(wt), "clean", "-fdq"],
                    capture_output=True, check=False,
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
                print(f"ERR {cid}: rc={proc.returncode} {proc.stderr[:200]}", flush=True)
                continue
            findings = json.loads(proc.stdout).get("findings", [])
            tokens = rec.get("tokens", [])
            hits = []
            for f in findings:
                if (f.get("doc_path") or "").replace("\\", "/") != rec["doc_path"]:
                    continue
                blob = (
                    f"{f.get('raw_text', '')} {f.get('normalized', '')} "
                    f"{f.get('message', '')}"
                ).lower()
                if f.get("line_start") in deleted or any(t.lower() in blob for t in tokens):
                    hits.append(f)
            out = {
                "cid": cid,
                "source": "stage10_tuned",
                "repo": slug,
                "kind": rec["kind"],
                "fix_sha": fix_full,
                "rem_sha": rem_full,
                "parent_sha": parent,
                "since_ref": since_ref,
                "doc_path": rec["doc_path"],
                "tokens": tokens,
                "deleted_lines": deleted,
                "external_url": cid in EXTERNAL,
                "since_caught": bool(hits),
                "since_findings_total": len(findings),
                "since_seconds": round(elapsed, 2),
                "hits": hits,
            }
            results.append(out)
            print(
                f"{cid} {slug:28s} since={'YES' if hits else 'no ':3s} "
                f"findings={len(findings):2d} {elapsed:5.2f}s {rec['doc_path']}",
                flush=True,
            )
    finally:
        for clone_rel, wt in worktrees.items():
            base_repo = CACHE / clone_rel
            subprocess.run(
                ["git", "-C", str(base_repo), "worktree", "remove", "--force", str(wt)],
                capture_output=True,
            )
            shutil.rmtree(wt, ignore_errors=True)
    OUT_JSON.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    for label, group in (
        ("tuned_all", results),
        ("tuned_in_scope", [r for r in results if not r["external_url"]]),
    ):
        n = len(group)
        k = sum(1 for r in group if r["since_caught"])
        lo, hi = wilson(k, n)
        print(
            f"=== {label}: {k}/{n} = {k / n:.1%} "
            f"(Wilson 95% {lo:.1%}-{hi:.1%}) ==="
            if n else f"=== {label}: n=0 ==="
        )
    print("Excluded external-URL cases:", sorted(r["cid"] for r in results if r["external_url"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
