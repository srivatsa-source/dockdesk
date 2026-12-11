"""Rank time-travel candidates by claim-like lines removed from docs.

Read-only: git show + regex only. Never executes target repo code.
"""

from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path

CLAIM_HINT_RE = re.compile(
    r"(--[A-Za-z][\w-]+|`[A-Z][A-Z0-9_]{2,}`|\$[A-Z][A-Z0-9_]{2,}|"
    r"[\w./-]+\.(?:py|js|ts|md|rst|json|toml|cfg|yaml|yml)|"
    r"\b(?:python|node|npm|pnpm|yarn|make|cargo|go)\b|"
    r"\b\d+\.\d+(?:\.\d+)?\b)"
)
CODE_REMOVE_RE = re.compile(
    r"(?:remove_argument|add_argument|click\.option|@click\.option|@click\.argument|"
    r"os\.environ|getenv|process\.env|\.option\(|\.argument\(|\.command\(|"
    r"[\"']--[\w-]+[\"']|[\"'][A-Z][A-Z0-9_]{2,}[\"'])"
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
    return proc.stdout if proc.returncode == 0 else ""


def doc_removed_claim_lines(repo: Path, sha: str, docs: list[str]) -> list[str]:
    out = _git(repo, "show", "--unified=0", "--format=", sha, "--", *docs)
    hits: list[str] = []
    current = ""
    for line in out.splitlines():
        if line.startswith("+++ b/"):
            current = line[6:]
            continue
        if line.startswith("-") and not line.startswith("---"):
            body = line[1:].strip()
            if body and CLAIM_HINT_RE.search(body):
                hits.append(f"{current}: {body[:160]}")
    return hits


def code_removed_claim_lines(repo: Path, sha: str, code: list[str]) -> list[str]:
    out = _git(repo, "show", "--unified=0", "--format=", sha, "--", *code)
    hits: list[str] = []
    current = ""
    for line in out.splitlines():
        if line.startswith("+++ b/"):
            current = line[6:]
            continue
        if line.startswith("-") and not line.startswith("---"):
            body = line[1:].strip()
            if body and CODE_REMOVE_RE.search(body):
                hits.append(f"{current}: {body[:160]}")
    return hits


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("repo", type=Path)
    parser.add_argument("--limit", type=int, default=1500)
    parser.add_argument("--max", type=int, default=40)
    args = parser.parse_args()

    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from time_travel import find_candidates  # local import: script path

    cands = find_candidates(args.repo.resolve(), args.limit)
    ranked: list[tuple[int, dict, list[str], list[str]]] = []
    for c in cands:
        docs = [str(p) for p in c["docs"]]
        code = [str(p) for p in c["code"]]
        dh = doc_removed_claim_lines(args.repo.resolve(), str(c["sha"]), docs)
        ch = code_removed_claim_lines(args.repo.resolve(), str(c["sha"]), code)
        if dh and ch:
            ranked.append((len(dh), c, dh, ch))
    ranked.sort(key=lambda x: x[0], reverse=True)
    for _n, c, dh, ch in ranked[: args.max]:
        print(f"=== {str(c['sha'])[:10]} {c['subject']}")
        print("  doc removed claim-like lines:")
        for line in dh[:4]:
            print(f"    - {line}")
        print("  code removed claim-like lines:")
        for line in ch[:4]:
            print(f"    - {line}")
    print(f"\n{len(ranked)} ranked candidate(s) in {args.repo}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
