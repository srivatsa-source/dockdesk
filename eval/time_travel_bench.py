"""Time-travel recall benchmark: full-repo vs `--since` recall on stale docs.

For each case (a commit that fixed a doc claim which was false at its parent):
1. materialize the parent commit in a detached git worktree of the read-only clone;
2. run a full-repo `dockdesk check` and record whether the stale token is reported;
3. find the commit that removed/renamed the referenced target, then run
   `dockdesk check --since <removal>` at the same parent and record whether the
   stale token is reported by the change-scoped run.

Nothing from the target repository is installed, imported, built, or run.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import tomllib

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".eval-cache"
DEFAULT_CASES = ROOT / "eval" / "time_travel_cases.toml"
DEFAULT_OUT = ROOT / "eval" / "time_travel_results.json"
CODE_GLOBS = (
    "*.py",
    "*.pyi",
    "*.js",
    "*.jsx",
    "*.ts",
    "*.tsx",
    "*.mjs",
    "*.cjs",
    "*.go",
    "*.rs",
    "*.toml",
    "*.cfg",
    "*.ini",
    "*.yaml",
    "*.yml",
    "*.sh",
    "Makefile",
)


def git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return proc.stdout.strip() if proc.returncode == 0 else ""


def run_check(worktree: Path, extra: list[str]) -> tuple[dict[str, Any], float]:
    cmd = [
        sys.executable,
        "-m",
        "dockdesk",
        "check",
        "-C",
        str(worktree),
        "--no-baseline",
        "--format",
        "json",
        "--fail-on",
        "never",
        *extra,
    ]
    started = time.perf_counter()
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    elapsed = time.perf_counter() - started
    if proc.returncode not in (0, 1):
        raise RuntimeError(f"dockdesk failed ({proc.returncode}): {proc.stderr[:400]}")
    return json.loads(proc.stdout), elapsed


def run_impact(worktree: Path, since: str) -> list[dict[str, Any]]:
    cmd = [
        sys.executable,
        "-m",
        "dockdesk",
        "impact",
        "-C",
        str(worktree),
        "--since",
        since,
        "--format",
        "json",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        return []
    return json.loads(proc.stdout).get("impacted", [])


def token_hits(payload: dict[str, Any], doc: str, token: str) -> list[dict[str, Any]]:
    hits = []
    for finding in payload.get("findings", []):
        if finding.get("doc_path") != doc:
            continue
        blob = " ".join(
            str(finding.get(key) or "") for key in ("normalized", "message", "raw_text")
        )
        if token in blob:
            hits.append(finding)
    return hits


def removal_commit(repo: Path, parent: str, token: str, kind: str, doc: str) -> str:
    if kind == "path":
        rel = token[2:] if token.startswith("./") else token
        candidates = [rel]
        doc_dir = Path(doc).parent.as_posix()
        if doc_dir != ".":
            candidates.append(f"{doc_dir}/{rel}")
        for cand in candidates:
            sha = git(repo, "log", "-1", "--format=%H", "--diff-filter=DR", parent, "--", cand)
            if sha:
                return sha
        return ""
    sha = git(repo, "log", "-1", "--format=%H", f"-S{token}", parent, "--", *CODE_GLOBS)
    return sha


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--workdir", type=Path, default=CACHE / "tt-worktrees")
    parser.add_argument("--keep-worktrees", action="store_true")
    parser.add_argument("--only", default="", help="Only run cases whose sha starts with this.")
    args = parser.parse_args()

    data = tomllib.loads(args.cases.read_text(encoding="utf-8"))
    cases = [case for case in data["cases"] if not args.only or case["sha"].startswith(args.only)]
    args.workdir.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []
    for case in cases:
        repo_dir = CACHE / case["repo"]
        sha = case["sha"]
        parent = git(repo_dir, "rev-parse", f"{sha}^")
        if not parent:
            raise SystemExit(f"missing parent for {sha} in {repo_dir}")
        worktree = args.workdir / f"{case['repo']}-{sha[:10]}"
        if worktree.exists():
            shutil.rmtree(worktree, ignore_errors=True)
        add = subprocess.run(
            [
                "git",
                "-C",
                str(repo_dir),
                "worktree",
                "add",
                "--detach",
                "--force",
                str(worktree),
                parent,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if add.returncode != 0:
            raise SystemExit(f"worktree add failed: {add.stderr.strip()}")

        try:
            extracted = False
            try:
                sys.path.insert(0, str(ROOT / "src"))
                from dockdesk.discovery import Discovery
                from dockdesk.extract.markdown import extract_claims_from_file
                from dockdesk.facts.index import FactIndex

                discovery = Discovery(worktree).discover()
                fact_index = FactIndex.build(worktree, discovery.code_files)
                doc_file = worktree / case["doc"]
                claims = extract_claims_from_file(
                    doc_file, worktree, cli_names=fact_index.cli_names
                )
                extracted = any(
                    case["token"] in claim.normalized or case["token"] in claim.raw_text
                    for claim in claims
                )
            except Exception as exc:  # pragma: no cover - defensive
                print(f"  extraction probe failed: {exc}")

            full, full_seconds = run_check(worktree, [])
            full_hits = token_hits(full, case["doc"], case["token"])
            removal = removal_commit(repo_dir, parent, case["token"], case["kind"], case["doc"])
            since_payload: dict[str, Any] | None = None
            since_seconds = 0.0
            since_hits: list[dict[str, Any]] = []
            since_selected = False
            if removal:
                impacted = run_impact(worktree, removal)
                since_selected = any(
                    item.get("doc_path") == case["doc"]
                    and case["token"] in str(item.get("normalized"))
                    for item in impacted
                )
                since_payload, since_seconds = run_check(worktree, ["--since", removal])
                since_hits = token_hits(since_payload, case["doc"], case["token"])
            results.append(
                {
                    "repo": case["repo"],
                    "sha": sha,
                    "parent": parent,
                    "doc": case["doc"],
                    "token": case["token"],
                    "kind": case["kind"],
                    "removal": removal,
                    "extracted": extracted,
                    "full_reported": bool(full_hits),
                    "full_message": full_hits[0]["message"] if full_hits else "",
                    "full_findings": len(full.get("findings", [])),
                    "since_reported": bool(since_hits),
                    "since_selected": since_selected,
                    "since_message": since_hits[0]["message"] if since_hits else "",
                    "since_findings": (
                        len(since_payload.get("findings", [])) if since_payload else None
                    ),
                    "full_seconds": round(full_seconds, 3),
                    "since_seconds": round(since_seconds, 3),
                }
            )
            print(
                f"{case['repo']:14} {sha[:10]}"
                f" ext={'Y' if extracted else 'n'}"
                f" full={'Y' if full_hits else 'n'}"
                f" since={'Y' if since_hits else ('n' if removal else '-')}"
                f" sel={'Y' if since_selected else ('n' if removal else '-')}"
                f"  {case['token']}"
            )
        finally:
            if not args.keep_worktrees:
                subprocess.run(
                    ["git", "-C", str(repo_dir), "worktree", "remove", "--force", str(worktree)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                shutil.rmtree(worktree, ignore_errors=True)

    args.out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    extracted_n = sum(1 for r in results if r["extracted"])
    full_hits_n = sum(1 for r in results if r["full_reported"])
    since_cases = [r for r in results if r["removal"]]
    since_hits_n = sum(1 for r in since_cases if r["since_reported"])
    since_selected_n = sum(1 for r in since_cases if r["since_selected"])
    print(f"\ncases={len(results)}")
    print(f"claim extracted    {extracted_n}/{len(results)} = {extracted_n / len(results):.1%}")
    print(f"full-repo recall   {full_hits_n}/{len(results)} = {full_hits_n / len(results):.1%}")
    if since_cases:
        print(
            f"impact selection   {since_selected_n}/{len(since_cases)} = "
            f"{since_selected_n / len(since_cases):.1%} (cases with a removal commit)"
        )
        print(
            f"--since recall     {since_hits_n}/{len(since_cases)} = "
            f"{since_hits_n / len(since_cases):.1%} (cases with a removal commit)"
        )
    print(f"results -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
