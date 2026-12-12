"""Find commits that fix docs which were stale at the parent commit.

Ground truth: a commit that edits a doc line containing a strong claim token
(CLI flag, ENV_VAR, or slash-qualified file path) where that token is absent
from the parent commit's code/manifests. Such a token was already false when
the doc was written, so the fixing commit is independent evidence of staleness.

Read-only git inspection only; target repository code is never executed.
"""

from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path

DOC_EXTS = (".md", ".rst", ".mdx", ".mdc")
SKIP_DOC_NAMES = (
    "changelog.md",
    "changelog.rst",
    "changes.md",
    "history.md",
    "news.md",
    "releases.md",
)
CODE_GLOBS = (
    "*.py",
    "*.pyi",
    "*.js",
    "*.jsx",
    "*.ts",
    "*.tsx",
    "*.mjs",
    "*.cjs",
    "*.toml",
    "*.cfg",
    "*.ini",
    "*.json",
    "*.yaml",
    "*.yml",
    "*.sh",
    "Makefile",
    "Dockerfile",
)
# Strong claim shapes only: keep prose words (TEXT, INTEGER, JSON) out.
FLAG_RE = re.compile(r"(?<![\w-])--[a-z][a-z0-9-]{1,}")
ENV_RE = re.compile(r"(?<![\w$])[A-Z][A-Z0-9]*_[A-Z0-9_]{2,}(?![\w])")
PATH_RE = re.compile(
    r"(?<![\w./-])(?:[\w.-]+/)+[\w.-]+\.(?:"
    r"py|pyi|js|jsx|ts|tsx|mjs|cjs|md|mdx|rst|json|toml|cfg|yaml|yml|sh|txt"
    r")(?![\w])"
)
HUNK_RE = re.compile(r"^@@ -(\d+)(?:,\d+)? \+\d+(?:,\d+)? @@")
MAX_TOKENS_GREP = 120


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


def _git_rc(repo: Path, *args: str) -> int:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    ).returncode


def doc_removed_lines(repo: Path, sha: str, docs: list[str]) -> list[tuple[str, int, str]]:
    out = _git(repo, "show", "--unified=0", "--format=", sha, "--", *docs)
    rows: list[tuple[str, int, str]] = []
    path = ""
    old_line = 0
    for line in out.splitlines():
        if line.startswith("+++ b/"):
            path = line[6:]
            continue
        m = HUNK_RE.match(line)
        if m:
            old_line = int(m.group(1))
            continue
        if line.startswith("-") and not line.startswith("---"):
            rows.append((path, old_line, line[1:]))
            old_line += 1
        elif line.startswith(" "):
            old_line += 1
    return rows


def strong_tokens(text: str) -> set[str]:
    out: set[str] = set()
    out.update(m.group(0) for m in FLAG_RE.finditer(text))
    out.update(m.group(0) for m in ENV_RE.finditer(text))
    out.update(m.group(0) for m in PATH_RE.finditer(text))
    return {t for t in out if len(t) >= 4}


PLACEHOLDER_PREFIXES = (
    "path/to/",
    "your/",
    "example/",
    "examples/",
    "my/",
    "some/",
    "foo/",
    "bar/",
    "src/your",
    "./path/",
)


def is_placeholder(token: str) -> bool:
    low = token.lower()
    return any(low.startswith(p) for p in PLACEHOLDER_PREFIXES) or "<" in token or ">" in token


def path_exists(repo: Path, parent: str, token: str, doc_dir: str = "") -> bool:
    rel = token[2:] if token.startswith("./") else token
    if rel.startswith("../") and doc_dir:
        # Resolve doc-relative parents against the document's own directory.
        parts = Path(doc_dir).parts
        while rel.startswith("../") and parts:
            rel = rel[3:]
            parts = parts[:-1]
        rel = "/".join((*parts, rel)) if parts else rel
    candidates = [rel]
    if doc_dir and not rel.startswith(doc_dir + "/"):
        candidates.append(f"{doc_dir}/{rel}")
    return any(_git_rc(repo, "cat-file", "-e", f"{parent}:{c}") == 0 for c in candidates)


def present_in_parent(repo: Path, parent: str, tokens: set[str], doc_dir: str = "") -> set[str]:
    """Return tokens that still appear in the parent's code tree or file tree."""
    flags_envs = {t for t in tokens if not t.startswith("./") and "/" not in t}
    paths = {t for t in tokens if t not in flags_envs}
    present: set[str] = set()
    ordered = sorted(flags_envs)[:MAX_TOKENS_GREP]
    if ordered:
        args = ["grep", "-I", "-F"]
        for tok in ordered:
            args.extend(["-e", tok])
        args.extend([parent, "--", *CODE_GLOBS])
        text = _git(repo, *args)
        present.update(tok for tok in ordered if tok in text)
    for tok in paths:
        if path_exists(repo, parent, tok, doc_dir):
            present.add(tok)
    return present


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("repo", type=Path)
    parser.add_argument("--limit", type=int, default=300)
    parser.add_argument("--max", type=int, default=30)
    args = parser.parse_args()
    repo = args.repo.resolve()

    shas = _git(
        repo, "log", f"-n{args.limit}", "--format=%H", "HEAD", "--", "*.md", "*.rst"
    ).split()
    found = 0
    for sha in shas:
        name_status = _git(repo, "show", "--name-status", "--format=", "--no-renames", sha)
        files = [line.split("\t")[-1] for line in name_status.splitlines() if "\t" in line]
        docs = [
            p
            for p in files
            if p.lower().endswith(DOC_EXTS)
            and not p.rsplit("/", 1)[-1].lower().startswith(SKIP_DOC_NAMES)
        ]
        if not docs:
            continue
        parent = f"{sha}^"
        if _git_rc(repo, "cat-file", "-e", parent) != 0:
            continue
        removed = doc_removed_lines(repo, sha, docs)
        if not removed:
            continue
        token_rows: dict[str, list[tuple[str, int, str]]] = {}
        for path, line_no, text in removed:
            for tok in strong_tokens(text):
                token_rows.setdefault(tok, []).append((path, line_no, text))
        if not token_rows:
            continue
        stale: dict[str, list[tuple[str, int, str]]] = {}
        flag_envs = {t for t in token_rows if not t.startswith("./") and "/" not in t}
        present = present_in_parent(repo, parent, flag_envs) if flag_envs else set()
        for tok, rows in token_rows.items():
            if is_placeholder(tok) or tok in present:
                continue
            if tok not in flag_envs:
                doc_dir = Path(rows[0][0]).parent.as_posix()
                if doc_dir == ".":
                    doc_dir = ""
                if path_exists(repo, parent, tok, doc_dir):
                    continue
            stale[tok] = rows
        if not stale:
            continue
        subject = _git(repo, "log", "-1", "--format=%s", sha).strip()
        print(f"=== {sha[:10]} {subject}")
        for tok, rows in sorted(stale.items()):
            path, line_no, text = rows[0]
            print(f"  - {tok}  {path}:{line_no}  | {text.strip()[:110]}")
        found += 1
        if found >= args.max:
            break
    print(f"\n{found} stale-doc fix commit(s) found in {repo}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
