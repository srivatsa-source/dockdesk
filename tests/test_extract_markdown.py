"""Tests for Markdown & RST claim extraction, exact line numbers, and inline ignores."""

from __future__ import annotations

from pathlib import Path

from dockdesk.extract.markdown import extract_claims_from_file, extract_heading_slugs


def test_heading_slugs_duplicates_and_custom_anchors() -> None:
    md = (
        "# Setup\n"
        "## Install & Run\n"
        "## Setup\n"
        "### Custom {#my-custom-id}\n"
        '<a name="legacy-anchor"></a>\n'
    )
    slugs = extract_heading_slugs(md)
    assert "setup" in slugs
    assert "setup-1" in slugs
    assert "install--run" in slugs
    assert "my-custom-id" in slugs
    assert "legacy-anchor" in slugs


def test_heading_slugs_accept_spaced_custom_ids() -> None:
    md = "## In a hurry { #in-a-hurry }\n## Plain\n"
    slugs = extract_heading_slugs(md)
    assert "in-a-hurry" in slugs
    assert "plain" in slugs
    assert not any("#" in slug for slug in slugs)


def test_multiline_exact_line_numbers_and_ignores(tmp_path: Path) -> None:
    doc = tmp_path / "README.md"
    doc.write_text(
        "# Title\n"
        "\n"
        "Line three `first.py`\n"
        "and line four `second.py`.\n"
        "\n"
        "<!-- dockdesk-ignore -->\n"
        "Ignored line seven `ignored.py`.\n"
        "\n"
        "Line nine `kept.py` <!-- dockdesk-ignore -->\n"
        "\n"
        "```bash\n"
        "# comment\n"
        "$ EXPORT_VAR=1 mycli run --flag-a \\\n"
        "  --flag-b\n"
        "```\n",
        encoding="utf-8",
    )

    claims = extract_claims_from_file(doc, tmp_path, cli_names={"mycli"})
    by_norm = {c.normalized: c for c in claims}
    assert by_norm["first.py"].line_start == 3
    assert by_norm["second.py"].line_start == 4
    assert "ignored.py" not in by_norm
    assert "kept.py" not in by_norm
    assert by_norm["EXPORT_VAR"].line_start == 13
    assert by_norm["--flag-a"].line_start == 13
    assert by_norm["--flag-b"].line_start == 13


def test_ignore_file_directive(tmp_path: Path) -> None:
    doc = tmp_path / "README.md"
    doc.write_text("<!-- dockdesk-ignore-file -->\nSee `missing.py`.\n", encoding="utf-8")
    assert extract_claims_from_file(doc, tmp_path) == []


def test_rst_best_effort_extraction(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    rst = docs / "guide.rst"
    rst.write_text(
        "Guide\n"
        "=====\n\n"
        "Requires Python 3.10+.\n"
        "See ``src/app.py`` and `Other <other.md>`_ and ``mycli --bad``.\n",
        encoding="utf-8",
    )
    claims = extract_claims_from_file(rst, tmp_path, cli_names={"mycli"})
    kinds = {(c.kind, c.normalized) for c in claims}
    assert ("version", "python:>=3.10") in kinds
    assert ("file_path", "src/app.py") in kinds
    assert ("link", "other.md") in kinds
    assert ("cli_flag", "--bad") in kinds


def test_badges_yaml_json_shell_exports_and_inline_commands(tmp_path: Path) -> None:
    doc = tmp_path / "README.md"
    doc.write_text(
        "# App\n\n"
        "![py](https://img.shields.io/badge/python-3.11+-blue)\n"
        "![node](https://img.shields.io/badge/nodejs-20-green)\n\n"
        "Run `npm run lint` or `mycli --flag-x` or `mycli` with `--flag-y`.\n\n"
        "History note: added in Python 3.12.\n\n"
        "```bash\n"
        "export APP_MODE=prod\n"
        "sudo uvx mycli deploy --dry-run\n"
        "docker-compose up web\n"
        "uv run poe check\n"
        "```\n\n"
        "```yaml\n"
        "server:\n"
        "  host: localhost\n"
        "  # comment\n"
        "- list_item\n"
        "```\n\n"
        "```json\n"
        "// comment\n"
        '{"timeout": 5}\n'
        "```\n",
        encoding="utf-8",
    )
    claims = extract_claims_from_file(doc, tmp_path, cli_names={"mycli"})
    kinds_norms = {(c.kind, c.normalized) for c in claims}
    assert ("version", "python:>=3.11") in kinds_norms
    assert ("version", "node:==20") in kinds_norms
    assert ("cli_command", "npm run lint") in kinds_norms
    assert ("cli_flag", "--flag-x") in kinds_norms
    assert ("cli_flag", "--flag-y") in kinds_norms
    assert ("env_var", "APP_MODE") in kinds_norms
    assert ("cli_command", "mycli deploy") in kinds_norms
    assert ("cli_flag", "--dry-run") in kinds_norms
    assert ("cli_command", "docker compose up web") in kinds_norms
    assert ("cli_command", "poe check") in kinds_norms
    assert ("config_key", "server.host") in kinds_norms
    assert ("config_key", "timeout") in kinds_norms
    assert not any(c.kind == "version" and "3.12" in c.normalized for c in claims)


def test_mdx_jsx_comments_ignored(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    doc = docs / "page.mdx"
    doc.write_text(
        "# Page\n\n"
        "{/* [commented](#nope) */}\n"
        "[real](#page)\n",
        encoding="utf-8",
    )
    claims = extract_claims_from_file(doc, tmp_path)
    assert [(c.normalized, c.line_start) for c in claims] == [("#page", 4)]
