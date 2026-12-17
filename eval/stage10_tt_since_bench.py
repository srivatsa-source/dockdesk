"""Stage 10 Gate Step 6: 15-case time-travel recall benchmark in `--since` mode.

Every case pairs a verified removal/rename commit (`rem`) with a downstream doc-fix
commit (`fix`) across 5 `--filter=blob:none` partial clones. At `parent = fix^`,
the doc line still references the stale target while code/files already lack it.
DockDesk runs `check --since <rem>^` (so the diff contains `rem` through `fix^`)
and records whether the stale line/token was flagged, plus the exact miss root cause.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".eval-cache"
OUT_JSON = ROOT / "eval" / "stage10_tt_since_results.json"


@dataclass(frozen=True)
class TTCase:
    cid: str
    repo_slug: str
    clone_rel: str
    fix_sha: str
    rem_sha: str
    kind: str
    doc_path: str
    tokens: tuple[str, ...]


CASES: list[TTCase] = [
    # 1. httpie/cli (4)
    TTCase(
        "TT01", "httpie/cli", "tt-httpie",
        "fe8b547cc7b67c9ca7982ada55de6dc5d072037e", "2ffd8d9d9b",
        "cli_command (Makefile target)", "CONTRIBUTING.rst", ("make init", "init"),
    ),
    TTCase(
        "TT02", "httpie/cli", "tt-httpie",
        "a15fd6f966a72c0d40e8a65f0d91779d6963a516", "4f1c9441c5b98bb36b542023555457ccfe479448",
        "cli_flag", "docs/README.md", ("--response-as",),
    ),
    TTCase(
        "TT03", "httpie/cli", "tt-httpie",
        "c7657e3c4b51d86be9d62c2b9d05f5371a2b02fc", "923a8b71bd68c56b2dc1c39e26b9605fe16be495",
        "cli_flag", "README.rst", ("--traceback",),
    ),
    TTCase(
        "TT04", "httpie/cli", "tt-httpie",
        "dd2c9513f3d0ede22252435a791285c073f127da", "a5288f0cd6fd84da655ef6c1366ba93f2ccd5ada",
        "link/file_path (workflow)", "docs/packaging/README.md", ("release.yml",),
    ),
    # 2. pallets/click (2)
    TTCase(
        "TT05", "pallets/click", "tt-click",
        "3ee9309b9c1804528842392c461526760bff0035", "97b300c41b6b241570f598f387e2e018844be0f4",
        "file_path (workflow)", "docs/contributing.md", (".github/workflows/test-flask.yaml",),
    ),
    TTCase(
        "TT06", "pallets/click", "tt-click",
        "32ac271a8c566945c6b60d8ee4c74f82284594cb", "97b300c41b6b241570f598f387e2e018844be0f4",
        "file_path (workflow)", "docs/contributing.md", (".github/workflows/test-flask.yaml",),
    ),
    # 3. psf/black (3)
    TTCase(
        "TT07", "psf/black", "tt-black",
        "74371e2041a3120a049ced8f1cab0e7a6bc8ecd3", "a57ab326b20b720518ab6f513bd0f8ba357d8d86",
        "file_path", "docs/usage_and_configuration/the_basics.md", ("src/black_primer/cli.py",),
    ),
    TTCase(
        "TT08", "psf/black", "tt-black",
        "c7fc2438cbd8ef66f2b9899e6b5094a8c89af63c", "a57ab326b20b720518ab6f513bd0f8ba357d8d86",
        "file_path", "docs/usage_and_configuration/the_basics.md", ("src/black_primer/cli.py",),
    ),
    TTCase(
        "TT09", "psf/black", "tt-black",
        "e974fc3c52959e9f01bf62bdcd0d8c100ce78985", "b4dca26c7d93f930bbd5a7b552807370b60d4298",
        "version (Python 3.7+)", "README.md", ("Python 3.7+", "3.7"),
    ),
    # 4. openai/openai-agents-python (1)
    TTCase(
        "TT10", "openai/openai-agents-python", "timetravel/openai__openai-agents-python",
        "64cd5dfc5a1579870dcbed0ea42b27aa84033fee", "12ce34d8438d6f1f7c964a261b89e069e8a0b3d3",
        "link/file_path", "docs/sandbox/clients.md",
        ("runloop", "runner.py", "RunloopSandboxClient"),
    ),
    # 5. pydantic/pydantic-ai (1)
    TTCase(
        "TT11", "pydantic/pydantic-ai", "timetravel/pydantic__pydantic-ai",
        "829a1dabab065a3665babb3b580979b3c77aef99", "ef13bc118",
        "file_path (AGENTS.md moved pkg)", "src/pydantic_ai_harness/AGENTS.md",
        ("agent_docs/index.md", "agent_docs/"),
    ),
    # 6. vercel/ai (4)
    TTCase(
        "TT12", "vercel/ai", "timetravel/vercel__ai",
        "d0e75d137d15adf362e164222c2844f3c2a9d67e", "c65f654be0e3764b5dec17858c0e01892a658ad3",
        "link (moved API ref)", "docs/pages/docs/api-reference.mdx",
        ("create-ai", "./api-reference/create-ai"),
    ),
    TTCase(
        "TT13", "vercel/ai", "timetravel/vercel__ai",
        "391124ef4144593fa6c975e844629768ab0993cf", "c65f654be0e3764b5dec17858c0e01892a658ad3",
        "link (moved API ref)", "docs/pages/docs/api-reference.mdx",
        ("huggingface-stream", "./api-reference/huggingface-stream"),
    ),
    TTCase(
        "TT14", "vercel/ai", "timetravel/vercel__ai",
        "bb80c3d82c5f01bf7f6d4c46265ed2b4946ee777", "c65f654be0e3764b5dec17858c0e01892a658ad3",
        "link (moved API ref)", "docs/pages/docs/api-reference/ai-stream.mdx",
        ("openai-stream", "./openai-stream"),
    ),
    TTCase(
        "TT15", "vercel/ai", "timetravel/vercel__ai",
        "61ec9f49a4d8a1f70c5f5db0cdb0067eb03cdaf5", "df3f90694",
        "link (moved guide)", "docs/pages/docs/getting-started.mdx", ("guides/openai",),
    ),
]


def _git(cwd: Path, *args: str, env: dict[str, str] | None = None) -> str:
    proc = subprocess.run(
        ["git", "-C", str(cwd), *args],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} in {cwd} failed: {proc.stderr.strip()}")
    return proc.stdout


def _deleted_lines(repo: Path, fix_sha: str, doc_path: str) -> list[int]:
    diff = _git(repo, "show", "-U0", fix_sha, "--", doc_path)
    lines: list[int] = []
    for raw in diff.splitlines():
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


def main() -> int:
    wt_root = CACHE / "tt-worktrees"
    wt_root.mkdir(parents=True, exist_ok=True)

    run_env = dict(os.environ)
    run_env["GIT_NO_LAZY_FETCH"] = "1"

    worktrees: dict[str, Path] = {}
    results: list[dict[str, Any]] = []

    try:
        for case in CASES:
            base_repo = CACHE / case.clone_rel
            fix_full = _git(base_repo, "rev-parse", case.fix_sha).strip()
            rem_full = _git(base_repo, "rev-parse", case.rem_sha).strip()
            parent = _git(base_repo, "rev-parse", f"{fix_full}^").strip()
            since_ref = _git(base_repo, "rev-parse", f"{rem_full}^").strip()
            fixed_lines = _deleted_lines(base_repo, fix_full, case.doc_path)

            wt = worktrees.get(case.clone_rel)
            if wt is None:
                wt = wt_root / ("gate_" + case.repo_slug.replace("/", "__"))
                if wt.exists():
                    subprocess.run(
                        ["git", "-C", str(base_repo), "worktree", "remove", "--force", str(wt)],
                        capture_output=True,
                    )
                    shutil.rmtree(wt, ignore_errors=True)
                subprocess.run(
                    [
                        "git", "-C", str(base_repo),
                        "worktree", "add", "--detach", "--force", str(wt), parent,
                    ],
                    capture_output=True,
                    check=True,
                    timeout=180,
                )
                worktrees[case.clone_rel] = wt
            else:
                subprocess.run(
                    ["git", "-C", str(wt), "checkout", "-f", parent],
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
            p_since = subprocess.run(
                [
                    sys.executable, "-m", "dockdesk", "check",
                    "-C", str(wt), "--since", since_ref,
                    "--no-baseline", "--format", "json", "--fail-on", "never",
                ],
                cwd=ROOT, env=run_env, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=180,
            )
            since_s = time.perf_counter() - t0
            if p_since.returncode not in (0, 1):
                raise RuntimeError(f"{case.cid} --since failed: {p_since.stderr[:300]}")
            data_since = json.loads(p_since.stdout)

            t1 = time.perf_counter()
            p_full = subprocess.run(
                [
                    sys.executable, "-m", "dockdesk", "check",
                    "-C", str(wt),
                    "--no-baseline", "--format", "json", "--fail-on", "never",
                ],
                cwd=ROOT, env=run_env, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=180,
            )
            full_s = time.perf_counter() - t1
            data_full = json.loads(p_full.stdout)

            p_imp = subprocess.run(
                [
                    sys.executable, "-m", "dockdesk", "impact",
                    "-C", str(wt), "--since", since_ref, "--format", "json",
                ],
                cwd=ROOT, env=run_env, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=120,
            )
            imp_items = (
                json.loads(p_imp.stdout).get("impacted", []) if p_imp.returncode == 0 else []
            )

            def _hits(
                findings: list[dict[str, Any]],
                c: TTCase = case,
                fl: list[int] = fixed_lines,
            ) -> list[dict[str, Any]]:
                out = []
                for f in findings:
                    if f.get("doc_path", "").replace("\\", "/") != c.doc_path:
                        continue
                    blob = (
                        f"{f.get('raw_text', '')} {f.get('normalized', '')} "
                        f"{f.get('message', '')}"
                    ).lower()
                    if f.get("line_start") in fl or any(t.lower() in blob for t in c.tokens):
                        out.append(f)
                return out

            since_hits = _hits(data_since.get("findings", []))
            full_hits = _hits(data_full.get("findings", []))
            same_doc_impact = [
                it for it in imp_items
                if it.get("doc_path", "").replace("\\", "/") == case.doc_path
                and any(
                    t.lower() in f"{it.get('normalized', '')} {it.get('line_start')}".lower()
                    for t in case.tokens
                )
            ]

            rec = {
                "cid": case.cid,
                "repo": case.repo_slug,
                "fix_sha": fix_full,
                "rem_sha": rem_full,
                "since_ref": since_ref,
                "parent_sha": parent,
                "kind": case.kind,
                "doc_path": case.doc_path,
                "fixed_lines": fixed_lines,
                "tokens": list(case.tokens),
                "since_caught": bool(since_hits),
                "full_caught": bool(full_hits),
                "impact_selected": bool(same_doc_impact),
                "since_findings_total": len(data_since.get("findings", [])),
                "full_findings_total": len(data_full.get("findings", [])),
                "since_seconds": round(since_s, 2),
                "full_seconds": round(full_s, 2),
                "since_hits": since_hits,
                "full_hits": full_hits,
            }
            results.append(rec)
            print(
                f"{case.cid} | {case.repo_slug:28s} | {case.kind:22s} | "
                f"since={'YES' if since_hits else 'no ':3s} "
                f"full={'YES' if full_hits else 'no ':3s} "
                f"imp={'Y' if same_doc_impact else 'n'} ({since_s:.1f}s) | {case.tokens[0]}",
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
    since_n = sum(1 for r in results if r["since_caught"])
    full_n = sum(1 for r in results if r["full_caught"])
    n_res = len(results)
    print(
        f"\n=== SUMMARY: --since recall {since_n}/{n_res} ({since_n / n_res:.1%}), "
        f"full-repo recall {full_n}/{n_res} ({full_n / n_res:.1%}) ===",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
