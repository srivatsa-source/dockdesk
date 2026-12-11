"""Time-travel recall benchmark helpers (read-only git inspection).

This module never imports, installs, builds, or runs code from a target repository.
It only shells out to read-only git commands and to the local DockDesk CLI.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

DOC_EXTS = (".md", ".rst", ".mdx", ".mdc", ".txt")
CODE_EXTS = (".py", ".pyi", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".toml", ".cfg")
KEYWORD_RE = re.compile(
    r"(docs?|readme|rename|remove|drop|deprecat|stale|outdated|obsolete|flag|option|env|script|command|path|update)",
    re.IGNORECASE,
)


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0:
        return ""
    return proc.stdout


def list_commits(repo: Path, limit: int = 1500) -> list[tuple[str, str]]:
    out = _git(repo, "log", f"-n{limit}", "--format=%H%x09%s", "HEAD")
    rows: list[tuple[str, str]] = []
    for line in out.splitlines():
        if "\t" not in line:
            continue
        sha, subject = line.split("\t", 1)
        rows.append((sha, subject))
    return rows


def commit_files(repo: Path, sha: str) -> list[tuple[str, str]]:
    """Return (status, path) pairs for a commit (status is A/M/D/R...)."""
    out = _git(repo, "show", "--name-status", "--format=", "--no-renames", sha)
    rows: list[tuple[str, str]] = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2:
            rows.append((parts[0][:1], parts[-1]))
    return rows


def is_doc(path: str) -> bool:
    return path.lower().endswith(DOC_EXTS)


def is_code(path: str) -> bool:
    if path.lower().endswith(CODE_EXTS):
        return True
    name = Path(path).name.lower()
    return name in ("makefile", "package.json", "pyproject.toml", "setup.cfg")


def find_candidates(repo: Path, limit: int = 1500) -> list[dict[str, object]]:
    candidates: list[dict[str, object]] = []
    for sha, subject in list_commits(repo, limit):
        files = commit_files(repo, sha)
        docs = [p for _s, p in files if is_doc(p)]
        code = [p for _s, p in files if is_code(p) and not is_doc(p)]
        if not docs or not code:
            continue
        if not KEYWORD_RE.search(subject):
            continue
        candidates.append(
            {
                "sha": sha,
                "subject": subject,
                "docs": docs[:8],
                "code": code[:8],
                "code_removed": any(s == "D" for s, p in files if is_code(p) and not is_doc(p)),
            }
        )
    return candidates


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("repo", type=Path)
    parser.add_argument("--limit", type=int, default=1500)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    cands = find_candidates(args.repo.resolve(), args.limit)
    if args.out:
        args.out.write_text(json.dumps(cands, indent=2), encoding="utf-8")
    for c in cands:
        print(f"{str(c['sha'])[:10]}  {c['subject']}")
        print(f"    docs: {', '.join(str(p) for p in c['docs'][:4])}")
        print(f"    code: {', '.join(str(p) for p in c['code'][:4])}")
    print(f"\n{len(cands)} candidate commit(s) in {args.repo}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
