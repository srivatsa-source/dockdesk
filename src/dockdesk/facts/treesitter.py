"""Tree-sitter parser registry and AST traversal helpers."""

from __future__ import annotations

import hashlib
import threading
from pathlib import Path
from typing import Iterator, Optional

from tree_sitter import Node, Parser, Tree
from tree_sitter_language_pack import SupportedLanguage, get_parser

_THREAD_LOCAL = threading.local()

EXTENSION_LANGUAGE: dict[str, SupportedLanguage] = {
    ".py": "python",
    ".pyi": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".mts": "typescript",
    ".cts": "typescript",
    ".tsx": "tsx",
}


def language_for_path(path: Path) -> Optional[SupportedLanguage]:
    """Return the tree-sitter language name for a source file path, or None."""
    return EXTENSION_LANGUAGE.get(path.suffix.lower())


def get_cached_parser(lang: SupportedLanguage) -> Parser:
    """Return a thread-local cached tree-sitter Parser for the given language."""
    parsers: dict[str, Parser] | None = getattr(_THREAD_LOCAL, "parsers", None)
    if parsers is None:
        parsers = {}
        _THREAD_LOCAL.parsers = parsers
    parser = parsers.get(lang)
    if parser is None:
        parser = get_parser(lang)
        parsers[lang] = parser
    return parser


def parse_bytes(data: bytes, lang: SupportedLanguage) -> Optional[Tree]:
    """Parse in-memory source bytes with a cached tree-sitter parser."""
    parser = get_cached_parser(lang)
    return parser.parse(data)


def parse_source(path: Path) -> Optional[tuple[Tree, bytes, SupportedLanguage]]:
    """Read and parse a source file with tree-sitter."""
    lang = language_for_path(path)
    if lang is None:
        return None
    try:
        data = path.read_bytes()
    except OSError:
        return None
    parser = get_cached_parser(lang)
    tree = parser.parse(data)
    return tree, data, lang


def sha256_bytes(data: bytes) -> str:
    """Compute a short content hash for a source file."""
    return hashlib.sha256(data).hexdigest()[:16]


def node_text(node: Optional[Node], source: bytes) -> str:
    """Decode UTF-8 source text for a tree-sitter node."""
    if node is None:
        return ""
    return source[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


def strip_quotes(text: str) -> str:
    """Strip surrounding single, double, or backtick quotes from a string literal."""
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"', "`"):
        return text[1:-1]
    for prefix in ("f", "r", "u", "b", "fr", "rf"):
        if (
            text.lower().startswith(prefix)
            and len(text) >= len(prefix) + 2
            and text[len(prefix)] == text[-1]
            and text[len(prefix)] in ("'", '"')
        ):
            return text[len(prefix) + 1:-1]
    return text


def iter_nodes(root: Node, target_types: Optional[set[str]] = None) -> Iterator[Node]:
    """Iterative depth-first traversal of a tree-sitter AST."""
    stack: list[Node] = [root]
    while stack:
        node = stack.pop()
        if target_types is None or node.type in target_types:
            yield node
        children = node.children
        if children:
            stack.extend(reversed(children))


def collect_nodes(root: Node, target_types: set[str]) -> dict[str, list[Node]]:
    """Single-pass AST traversal collecting nodes grouped by node type."""
    found: dict[str, list[Node]] = {t: [] for t in target_types}
    stack: list[Node] = [root]
    while stack:
        node = stack.pop()
        ntype = node.type
        if ntype in found:
            found[ntype].append(node)
        children = node.children
        if children:
            stack.extend(reversed(children))
    return found


NON_PRODUCT_DIRS = frozenset({
    "test",
    "tests",
    "__tests__",
    "spec",
    "examples",
    "example",
    "samples",
    "fixtures",
    "fixture",
    "conformance",
    "e2e",
    ".github",
    "script",
    "scripts",
    "extras",
    "release",
    "benchmarks",
})


def is_non_product_path(rel_path: str) -> bool:
    """Return True when `rel_path` lives under tests, examples, CI, or helper scripts."""
    norm = rel_path.replace("\\", "/")
    slash = norm.rfind("/")
    if slash <= 0:
        return False
    return any(seg.lower() in NON_PRODUCT_DIRS for seg in norm[:slash].split("/"))
