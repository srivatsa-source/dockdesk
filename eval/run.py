"""DockDesk v4 real-repo evaluation harness (stdlib + dockdesk only)."""

from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from dockdesk._compat import tomllib
from dockdesk.discovery import Discovery

ROOT = Path(__file__).resolve().parent.parent
LOCK_FILE = ROOT / "eval" / "repos.lock.toml"
CACHE_DIR = ROOT / ".eval-cache"
RESULTS_DIR = ROOT / "eval" / "results"
FINDINGS_CSV = ROOT / "eval" / "findings.csv"
ERRORS_JSON = RESULTS_DIR / "errors.json"
TIMEOUT_SECONDS = 120

_SUBPROCESS_RUNNER = """
import contextlib, ctypes, io, json, os, sys, time
from dockdesk.cli import main

def peak_rss_mb() -> float:
    if sys.platform == "win32":
        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_uint32),
                ("PageFaultCount", ctypes.c_uint32),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        k32.K32GetProcessMemoryInfo.argtypes = [
            ctypes.c_void_p, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), ctypes.c_uint32
        ]
        k32.K32GetProcessMemoryInfo.restype = ctypes.c_int
        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(counters)
        hproc = k32.GetCurrentProcess()
        if k32.K32GetProcessMemoryInfo(hproc, ctypes.byref(counters), counters.cb):
            return round(counters.PeakWorkingSetSize / (1024 * 1024), 2)
        return 0.0
    import resource
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    divisor = 1024 * 1024 if sys.platform == "darwin" else 1024
    return round(usage / divisor, 2)

repo_dir = sys.argv[1]
strict = sys.argv[2] == "1"
args = ["check", "-C", repo_dir, "--no-baseline", "--format", "json", "--fail-on", "never"]
if strict:
    args.append("--strict")

buf = io.StringIO()
err_buf = io.StringIO()
t0 = time.perf_counter()
exit_code = 0
with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err_buf):
    try:
        main.main(args=args, standalone_mode=False)
    except SystemExit as exc:
        exit_code = int(exc.code) if isinstance(exc.code, int) else 0
elapsed = time.perf_counter() - t0
print(json.dumps({
    "exit_code": exit_code,
    "elapsed": round(elapsed, 4),
    "peak_mb": peak_rss_mb(),
    "stdout": buf.getvalue(),
    "stderr": err_buf.getvalue(),
}))
"""


def _clone_repo(repo: str, branch: str, sha: str, dst: Path) -> tuple[bool, str]:
    if dst.exists():
        # Verify pinned SHA
        proc = subprocess.run(
            ["git", "-C", str(dst), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip() == sha:
            return True, "cached"
        shutil.rmtree(dst, ignore_errors=True)

    dst.parent.mkdir(parents=True, exist_ok=True)
    if repo == "srivatsa-source/dockdesk":
        cmd = ["git", "clone", "--no-local", "--branch", branch, str(ROOT), str(dst)]
    else:
        cmd = [
            "git",
            "-c",
            "core.longpaths=true",
            "clone",
            "--depth",
            "1",
            "--branch",
            branch,
            f"https://github.com/{repo}.git",
            str(dst),
        ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=False)
    if proc.returncode != 0:
        return False, proc.stderr.strip() or "git clone failed"

    head = subprocess.run(
        ["git", "-C", str(dst), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    if head != sha:
        fetch = subprocess.run(
            ["git", "-C", str(dst), "fetch", "--depth", "1", "origin", sha],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if fetch.returncode == 0:
            subprocess.run(
                ["git", "-C", str(dst), "checkout", "--detach", sha],
                capture_output=True,
                text=True,
                check=False,
            )
    return True, "cloned"


def _invoke_check(repo_dir: Path, strict: bool) -> dict[str, Any]:
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            [sys.executable, "-c", _SUBPROCESS_RUNNER, str(repo_dir), "1" if strict else "0"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {"error": "timeout", "elapsed": float(TIMEOUT_SECONDS)}

    wall = round(time.perf_counter() - t0, 4)
    if proc.returncode != 0:
        return {
            "error": "crash",
            "returncode": proc.returncode,
            "stderr": proc.stderr.strip(),
            "elapsed": wall,
        }
    try:
        wrapper = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        return {"error": f"wrapper_json_error: {exc}", "stdout": proc.stdout[:500], "elapsed": wall}

    if wrapper.get("exit_code", 0) not in (0, 1):
        return {
            "error": f"tool_exit_{wrapper.get('exit_code')}",
            "stderr": wrapper.get("stderr", ""),
            "elapsed": wrapper.get("elapsed", wall),
        }

    try:
        payload = json.loads(wrapper["stdout"])
    except json.JSONDecodeError as exc:
        return {
            "error": f"output_json_error: {exc}",
            "stdout": wrapper.get("stdout", "")[:500],
            "elapsed": wrapper.get("elapsed", wall),
        }

    return {
        "elapsed": wrapper.get("elapsed", wall),
        "peak_mb": wrapper.get("peak_mb", 0.0),
        "payload": payload,
    }


def _evidence_str(finding: dict[str, Any]) -> str:
    ev = finding.get("evidence") or []
    return "; ".join(f"{e['file']}:{e['line']}" for e in ev)


def _suggestion_str(finding: dict[str, Any]) -> str:
    sug = finding.get("suggestion")
    if not sug:
        return ""
    return f"{sug.get('old_text', '')} -> {sug.get('new_text', '')}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Run DockDesk v4 evaluation harness.")
    parser.add_argument("--lock", type=Path, default=LOCK_FILE)
    parser.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    parser.add_argument("--out-csv", type=Path, default=FINDINGS_CSV)
    args = parser.parse_args()

    lock_file: Path = args.lock
    results_dir: Path = args.results_dir
    findings_csv: Path = args.out_csv
    errors_json: Path = results_dir / "errors.json"

    lock_data = tomllib.loads(lock_file.read_text(encoding="utf-8"))
    repos = lock_data.get("repos", [])
    results_dir.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    errors_log: list[dict[str, Any]] = []
    csv_rows: list[list[Any]] = []
    summary_rows: list[dict[str, Any]] = []

    for entry in repos:
        group = entry["group"]
        repo = entry["repo"]
        branch = entry["branch"]
        sha = entry["sha"]
        slug = repo.replace("/", "__")
        dst = CACHE_DIR / slug

        ok, clone_msg = _clone_repo(repo, branch, sha, dst)
        if not ok:
            errors_log.append({"repo": repo, "stage": "clone", "error": clone_msg})
            print(f"[SKIP] {repo}: {clone_msg}")
            continue

        # Ensure cold start has no prior .dockdesk/index.sqlite
        dd_dir = dst / ".dockdesk"
        if dd_dir.exists():
            shutil.rmtree(dd_dir, ignore_errors=True)

        disc = Discovery(dst).discover()
        cold = _invoke_check(dst, strict=False)
        if "error" in cold:
            errors_log.append({"repo": repo, "stage": "cold", **cold})
            print(f"[ERROR] {repo} cold: {cold['error']}")
            continue

        warm = _invoke_check(dst, strict=False)
        if "error" in warm:
            errors_log.append({"repo": repo, "stage": "warm", **warm})
            print(f"[ERROR] {repo} warm: {warm['error']}")
            continue

        strict_res = _invoke_check(dst, strict=True)
        if "error" in strict_res:
            errors_log.append({"repo": repo, "stage": "strict", **strict_res})
            strict_payload: dict[str, Any] = {"findings": [], "summary": {}}
        else:
            strict_payload = strict_res["payload"]

        cold_payload = cold["payload"]
        normal_findings = cold_payload.get("findings", [])
        normal_keys = {
            (f["id"], f["severity"], f["message"]) for f in normal_findings
        }
        strict_only_findings = [
            f
            for f in strict_payload.get("findings", [])
            if (f["id"], f["severity"], f["message"]) not in normal_keys
        ]

        out_obj = {
            "group": group,
            "repo": repo,
            "branch": branch,
            "sha": sha,
            "clone_status": clone_msg,
            "doc_files": len(disc.doc_files),
            "code_files": len(disc.code_files),
            "files_scanned": len(disc.doc_files) + len(disc.code_files),
            "cold_seconds": cold["elapsed"],
            "warm_seconds": warm["elapsed"],
            "cold_peak_mb": cold["peak_mb"],
            "warm_peak_mb": warm["peak_mb"],
            "summary": cold_payload.get("summary", {}),
            "findings": normal_findings,
            "strict_only_findings": strict_only_findings,
        }
        (results_dir / f"{slug}.json").write_text(json.dumps(out_obj, indent=2), encoding="utf-8")

        for f in normal_findings:
            csv_rows.append([
                repo,
                sha[:7],
                f["doc_path"],
                f["line_start"],
                f["kind"],
                f["severity"],
                "false",
                f["message"],
                _evidence_str(f),
                _suggestion_str(f),
                "",
                "",
                "",
            ])
        for f in strict_only_findings:
            csv_rows.append([
                repo,
                sha[:7],
                f["doc_path"],
                f["line_start"],
                f["kind"],
                f["severity"],
                "true",
                f["message"],
                _evidence_str(f),
                _suggestion_str(f),
                "",
                "",
                "",
            ])

        summary = cold_payload.get("summary", {})
        summary_rows.append({
            "repo": repo,
            "files": len(disc.doc_files) + len(disc.code_files),
            "docs": len(disc.doc_files),
            "claims": summary.get("total_claims", 0),
            "errors": summary.get("errors", 0),
            "warnings": summary.get("warnings", 0),
            "strict_only": len(strict_only_findings),
            "cold_s": cold["elapsed"],
            "warm_s": warm["elapsed"],
            "peak_mb": cold["peak_mb"],
        })

    errors_json.write_text(json.dumps(errors_log, indent=2), encoding="utf-8")
    with open(findings_csv, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow([
            "repo",
            "sha",
            "doc_path",
            "line",
            "kind",
            "severity",
            "strict_only",
            "message",
            "evidence",
            "suggestion",
            "verdict",
            "confidence",
            "notes",
        ])
        writer.writerows(csv_rows)

    print(
        "| Repo | Files (Docs) | Claims | Errors | Warnings | Strict-Only "
        "| Cold (s) | Warm (s) | Peak MB |"
    )
    print("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for r in summary_rows:
        print(
            f"| {r['repo']} | {r['files']} ({r['docs']}) | {r['claims']} | "
            f"{r['errors']} | {r['warnings']} | {r['strict_only']} | "
            f"{r['cold_s']:.2f} | {r['warm_s']:.2f} | {r['peak_mb']:.1f} |"
        )
    print(f"\nErrors/crashes logged: {len(errors_log)}")
    return 1 if errors_log else 0


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUTF8", "1")
    raise SystemExit(main())
