"""Find commits that remove/rename a claim token in code and also touch docs.

Read-only git analysis. Never executes target repository code.
"""

from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path

DOC_EXTS = (".md", ".rst", ".mdx", ".mdc")
CODE_EXTS = (".py", ".pyi", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs")
FLAG_RE = re.compile(r"--[A-Za-z][A-Za-z0-9-]{1,}")
ENV_RE = re.compile(r"\b[A-Z][A-Z0-9_]{2,}\b")
PATH_RE = re.compile(
    r"\b[\w./-]+\.(?:py|pyi|js|jsx|ts|tsx|mjs|cjs|md|mdx|rst|json|toml|cfg|yaml|yml|sh)\b"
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


def tokens(text: str) -> set[str]:
    out: set[str] = set()
    out.update(m.group(0) for m in FLAG_RE.finditer(text))
    out.update(m.group(0) for m in ENV_RE.finditer(text))
    out.update(m.group(0) for m in PATH_RE.finditer(text))
    # drop common python/node tokens that are not project facts
    return {
        t
        for t in out
        if t
        not in {
            "README.md",
            "CHANGELOG.md",
            "CONTRIBUTING.md",
            "LICENSE",
            "package.json",
            "pyproject.toml",
            "setup.py",
            "setup.cfg",
            "index.js",
            "index.ts",
        }
    }


def removed_tokens(repo: Path, sha: str, paths: list[str]) -> set[str]:
    out = _git(repo, "show", "--unified=0", "--format=", sha, "--", *paths)
    text = "\n".join(
        line[1:]
        for line in out.splitlines()
        if line.startswith("-") and not line.startswith("---")
    )
    return tokens(text)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("repo", type=Path)
    parser.add_argument("--limit", type=int, default=400)
    args = parser.parse_args()
    repo = args.repo.resolve()

    shas = _git(
        repo, "log", f"-n{args.limit}", "--format=%H", "HEAD", "--", "*.md", "*.rst"
    ).split()
    hits = 0
    for sha in shas:
        name_status = _git(repo, "show", "--name-status", "--format=", "--no-renames", sha)
        files = [line.split("\t")[-1] for line in name_status.splitlines() if "\t" in line]
        docs = [p for p in files if p.lower().endswith(DOC_EXTS)]
        code = [p for p in files if p.lower().endswith(CODE_EXTS)]
        if not docs or not code:
            continue
        doc_toks = removed_tokens(repo, sha, docs)
        code_toks = removed_tokens(repo, sha, code)
        shared = doc_toks & code_toks
        if len(shared) < 1:
            continue
        subject = _git(repo, "log", "-1", "--format=%s", sha).strip()
        print(f"=== {sha[:10]} {subject}")
        print(f"  shared removed tokens: {', '.join(sorted(shared))}")
        hits += 1
    print(f"\n{hits} commit(s) with shared removed claim tokens in {repo}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
