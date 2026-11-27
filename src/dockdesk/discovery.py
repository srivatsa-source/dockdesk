"""Fast, gitignore-aware single-pass file discovery for repositories."""

from __future__ import annotations

import fnmatch
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import pathspec

CODE_EXTENSIONS: frozenset[str] = frozenset({
    ".py", ".pyi",
    ".js", ".jsx", ".mjs", ".cjs",
    ".ts", ".tsx", ".mts", ".cts",
    ".go", ".rs", ".java", ".rb", ".sh",
    ".yml", ".yaml", ".json", ".toml",
})

DOC_EXTENSIONS: frozenset[str] = frozenset({".md", ".mdx", ".rst", ".mdc"})

EXACT_DOC_NAMES: frozenset[str] = frozenset({
    "AGENTS.md",
    "CLAUDE.md",
    "GEMINI.md",
    ".cursorrules",
    ".windsurfrules",
})

SPECIAL_CODE_FILES: frozenset[str] = frozenset({
    "Dockerfile",
    "Makefile",
    "justfile",
    "package.json",
    "pyproject.toml",
    "Cargo.toml",
    "go.mod",
    ".nvmrc",
    ".python-version",
    ".env.example",
    "pnpm-lock.yaml",
    "package-lock.json",
    "yarn.lock",
    "bun.lockb",
    "bun.lock",
    "uv.lock",
    "poetry.lock",
    "Pipfile.lock",
})

# Dot-directories that may contain agent instruction files or CI configs.
ALLOWED_DOT_DIRS: frozenset[str] = frozenset({
    ".github",
    ".cursor",
})

ALWAYS_SKIP_DIRS: frozenset[str] = frozenset({
    ".git", ".hg", ".svn",
    "node_modules", "__pycache__", ".tox", ".nox",
    "venv", ".venv", "env",
    ".dockdesk", ".pytest_cache", ".mypy_cache", ".ruff_cache",
    "dist", "build", ".next", ".nuxt",
    "coverage", ".nyc_output",
    ".terraform", ".serverless",
})

DEFAULT_MAX_FILE_SIZE = 512 * 1024  # 512 KB


@dataclass(frozen=True)
class DiscoveredFiles:
    """Result of a single-pass repository discovery walk."""

    root: Path
    doc_files: list[Path]
    code_files: list[Path]
    all_rel_paths: tuple[str, ...] = ()


def load_gitignore_spec(root: Path) -> Optional[pathspec.GitIgnoreSpec]:
    """Load .gitignore patterns from the repository root."""
    gitignore_path = root / ".gitignore"
    if not gitignore_path.is_file():
        return None
    try:
        lines = gitignore_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return None
    if not lines:
        return None
    return pathspec.GitIgnoreSpec.from_lines(lines)


def is_doc_file(rel_posix: str, file_name: str) -> bool:
    """Return True when a relative path matches v4 auto-discovered doc sources."""
    upper = file_name.upper()
    if file_name in EXACT_DOC_NAMES:
        return True
    if upper.startswith(("README", "CONTRIBUTING")):
        ext = os.path.splitext(file_name)[1].lower()
        return ext in {".md", ".mdx", ".rst", ".txt", ""}
    if rel_posix == ".github/copilot-instructions.md":
        return True
    if rel_posix.startswith(".cursor/rules/") and file_name.endswith(".mdc"):
        return True
    if rel_posix.startswith("docs/") or "/docs/" in rel_posix:
        return os.path.splitext(file_name)[1].lower() in DOC_EXTENSIONS
    return False


class Discovery:
    """Single-pass repository scanner that respects .gitignore."""

    def __init__(
        self,
        root_dir: str | Path = ".",
        include_patterns: Optional[list[str]] = None,
        exclude_patterns: Optional[list[str]] = None,
        max_file_size: int = DEFAULT_MAX_FILE_SIZE,
        respect_gitignore: bool = True,
    ) -> None:
        self.root = Path(root_dir).resolve()
        self.include_patterns = include_patterns or []
        self.exclude_patterns = exclude_patterns or []
        self.max_file_size = max_file_size
        self.respect_gitignore = respect_gitignore
        self._gitignore = load_gitignore_spec(self.root) if respect_gitignore else None

    def _should_skip_dir(self, dir_name: str, rel_posix: str) -> bool:
        if dir_name in ALWAYS_SKIP_DIRS:
            return True
        if dir_name.startswith(".") and dir_name not in ALLOWED_DOT_DIRS and "/" not in rel_posix:
            return True
        if self._gitignore and self._gitignore.match_file(rel_posix + "/"):
            return True
        return any(
            fnmatch.fnmatch(rel_posix, pat) or fnmatch.fnmatch(dir_name, pat)
            for pat in self.exclude_patterns
        )

    def _matches_filters(self, rel_posix: str, file_name: str) -> bool:
        if self._gitignore and self._gitignore.match_file(rel_posix):
            return False
        if any(
            fnmatch.fnmatch(rel_posix, pat) or fnmatch.fnmatch(file_name, pat)
            for pat in self.exclude_patterns
        ):
            return False
        if self.include_patterns:
            return any(
                fnmatch.fnmatch(rel_posix, pat) or fnmatch.fnmatch(file_name, pat)
                for pat in self.include_patterns
            )
        return True

    def discover(self) -> DiscoveredFiles:
        """Walk the repository once and return sorted doc, code, and relative paths."""
        doc_files: list[Path] = []
        code_files: list[Path] = []
        all_rel_paths: list[str] = []
        root_str = str(self.root)
        lockfile_names = {
            "pnpm-lock.yaml",
            "package-lock.json",
            "yarn.lock",
            "bun.lockb",
            "bun.lock",
            "uv.lock",
            "poetry.lock",
            "Pipfile.lock",
        }

        for dirpath, dirnames, filenames in os.walk(root_str):
            rel_dir = os.path.relpath(dirpath, root_str)
            rel_dir_posix = "" if rel_dir == "." else rel_dir.replace(os.sep, "/")

            kept_dirs: list[str] = []
            for dname in dirnames:
                rel_sub = f"{rel_dir_posix}/{dname}" if rel_dir_posix else dname
                if not self._should_skip_dir(dname, rel_sub):
                    kept_dirs.append(dname)
            dirnames[:] = sorted(kept_dirs)

            for fname in sorted(filenames):
                rel_posix = f"{rel_dir_posix}/{fname}" if rel_dir_posix else fname
                if self._gitignore and self._gitignore.match_file(rel_posix):
                    continue
                all_rel_paths.append(rel_posix)
                if any(
                    fnmatch.fnmatch(rel_posix, pat) or fnmatch.fnmatch(fname, pat)
                    for pat in self.exclude_patterns
                ):
                    continue
                if self.include_patterns and not any(
                    fnmatch.fnmatch(rel_posix, pat) or fnmatch.fnmatch(fname, pat)
                    for pat in self.include_patterns
                ):
                    continue
                full_path = Path(dirpath) / fname
                try:
                    if (
                        fname not in lockfile_names
                        and full_path.stat().st_size > self.max_file_size
                    ):
                        continue
                except OSError:
                    continue

                ext = os.path.splitext(fname)[1].lower()
                if is_doc_file(rel_posix, fname):
                    doc_files.append(full_path)
                is_env_file = fname.startswith(".env")
                if ext in CODE_EXTENSIONS or fname in SPECIAL_CODE_FILES or is_env_file:
                    code_files.append(full_path)

        return DiscoveredFiles(
            root=self.root,
            doc_files=sorted(doc_files),
            code_files=sorted(code_files),
            all_rel_paths=tuple(sorted(all_rel_paths)),
        )
