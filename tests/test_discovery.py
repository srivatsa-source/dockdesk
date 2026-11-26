"""Tests for gitignore-aware repository discovery."""

from __future__ import annotations

from pathlib import Path

from dockdesk.discovery import Discovery


def test_discovery_finds_v4_docs_and_respects_gitignore(tmp_path: Path) -> None:
    (tmp_path / ".gitignore").write_text("ignored_dir/\n*.secret.md\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("# Demo\n", encoding="utf-8")
    (tmp_path / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")
    (tmp_path / "CLAUDE.md").write_text("# Claude\n", encoding="utf-8")

    cursor_rules = tmp_path / ".cursor" / "rules"
    cursor_rules.mkdir(parents=True)
    (cursor_rules / "style.mdc").write_text("# Rule\n", encoding="utf-8")

    github_dir = tmp_path / ".github"
    github_dir.mkdir()
    (github_dir / "copilot-instructions.md").write_text("# Copilot\n", encoding="utf-8")

    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "guide.md").write_text("# Guide\n", encoding="utf-8")
    (docs_dir / "ignored.secret.md").write_text("# Secret\n", encoding="utf-8")

    ignored_dir = tmp_path / "ignored_dir"
    ignored_dir.mkdir()
    (ignored_dir / "app.py").write_text("print('hi')\n", encoding="utf-8")

    src_dir = tmp_path / "src"
    src_dir.mkdir()
    (src_dir / "main.py").write_text("def run() -> None:\n    pass\n", encoding="utf-8")

    result = Discovery(tmp_path).discover()

    doc_rels = {p.relative_to(tmp_path).as_posix() for p in result.doc_files}
    code_rels = {p.relative_to(tmp_path).as_posix() for p in result.code_files}

    assert doc_rels == {
        "README.md",
        "AGENTS.md",
        "CLAUDE.md",
        ".cursor/rules/style.mdc",
        ".github/copilot-instructions.md",
        "docs/guide.md",
    }
    assert code_rels == {"src/main.py"}
