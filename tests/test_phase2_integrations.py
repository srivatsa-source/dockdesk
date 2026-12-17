"""Tests for Phase 2 integrations: link store, impact, agent rules, GitHub, and MCP."""

from __future__ import annotations

import asyncio
import io
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any
from unittest.mock import patch

from click.testing import CliRunner

from dockdesk.cli import main
from dockdesk.report.github import COMMENT_MARKER, upsert_pr_comment
from dockdesk.store import LinkStore


def _git(cwd: Path, *args: str, env: dict[str, str] | None = None) -> None:
    merged_env = dict(os.environ)
    if env:
        merged_env.update(env)
    subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        env=merged_env,
        check=True,
        capture_output=True,
        text=True,
    )


def _init_git_repo(root: Path) -> None:
    _git(root, "init")
    _git(root, "config", "user.email", "test@example.com")
    _git(root, "config", "user.name", "Tester")


def test_agent_file_lockfile_mismatch_and_near_miss(tmp_path: Path) -> None:
    (tmp_path / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n", encoding="utf-8")
    (tmp_path / "package.json").write_text(
        '{"name": "web", "scripts": {"test": "vitest", "build": "vite build"}}\n',
        encoding="utf-8",
    )
    (tmp_path / "AGENTS.md").write_text(
        "# Agent Instructions\n\n"
        "- Install global tool: `npm install -g typescript`\n"
        "- Run tests with `npm run test`\n"
        "- Build with `pnpm run build`\n",
        encoding="utf-8",
    )

    runner = CliRunner()
    res = runner.invoke(main, ["check", "-C", str(tmp_path), "--format", "json"])
    assert res.exit_code == 0
    data = json.loads(res.output)
    assert data["summary"]["errors"] == 0
    assert data["summary"]["warnings"] == 1
    finding = data["findings"][0]
    assert finding["severity"] == "warning"
    assert "pnpm-lock.yaml" in finding["message"]
    assert finding["suggestion"]["new_text"] == "pnpm"


def test_agent_file_git_staleness_warning(tmp_path: Path) -> None:
    _init_git_repo(tmp_path)
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n[project.scripts]\ndemo = "cli:main"\n',
        encoding="utf-8",
    )
    (tmp_path / "cli.py").write_text(
        "import click\n@click.command()\n@click.option('--fast', is_flag=True)\n"
        "def main(fast): pass\n",
        encoding="utf-8",
    )
    (tmp_path / "HANDOFF.md").write_text("# Handoff\n", encoding="utf-8")
    (tmp_path / "AGENTS.md").write_text(
        "Run `demo --fast`. Keep `HANDOFF.md` updated.\n", encoding="utf-8"
    )
    _git(
        tmp_path,
        "add",
        ".",
    )
    _git(
        tmp_path,
        "commit",
        "-m",
        "initial",
        env={
            "GIT_AUTHOR_DATE": "2025-01-01T00:00:00Z",
            "GIT_COMMITTER_DATE": "2025-01-01T00:00:00Z",
        },
    )

    # Same-commit check has no staleness warning
    runner = CliRunner()
    r_clean = runner.invoke(main, ["check", "-C", str(tmp_path), "--fail-on", "warning"])
    assert r_clean.exit_code == 0

    # Updating a living doc file (HANDOFF.md) does not trigger code staleness
    (tmp_path / "HANDOFF.md").write_text("# Handoff updated\n", encoding="utf-8")
    _git(tmp_path, "add", "HANDOFF.md")
    _git(
        tmp_path,
        "commit",
        "-m",
        "update handoff doc",
        env={
            "GIT_AUTHOR_DATE": "2025-01-15T00:00:00Z",
            "GIT_COMMITTER_DATE": "2025-01-15T00:00:00Z",
        },
    )
    r_doc_only = runner.invoke(main, ["check", "-C", str(tmp_path), "--fail-on", "warning"])
    assert r_doc_only.exit_code == 0

    # Later commit modifies cli.py without updating AGENTS.md
    (tmp_path / "cli.py").write_text(
        "import click\n@click.command()\n@click.option('--fast', is_flag=True)\n"
        "@click.option('--extra', is_flag=True)\n"
        "def main(fast, extra): pass\n",
        encoding="utf-8",
    )
    _git(tmp_path, "add", "cli.py")
    _git(
        tmp_path,
        "commit",
        "-m",
        "update cli",
        env={
            "GIT_AUTHOR_DATE": "2025-02-01T00:00:00Z",
            "GIT_COMMITTER_DATE": "2025-02-01T00:00:00Z",
        },
    )

    r_stale = runner.invoke(
        main, ["check", "-C", str(tmp_path), "--fail-on", "warning", "--format", "json"]
    )
    assert r_stale.exit_code == 1
    payload = json.loads(r_stale.output)
    assert payload["summary"]["warnings"] == 1
    assert "stale" in payload["findings"][0]["message"]


def test_impact_since_staged_and_link_store(tmp_path: Path) -> None:
    _init_git_repo(tmp_path)
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n[project.scripts]\ndemo = "cli:main"\n',
        encoding="utf-8",
    )
    (tmp_path / "cli.py").write_text(
        "import click\n@click.command()\n@click.option('--fast', is_flag=True)\n"
        "def main(fast): pass\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text("Run `demo --fast`.\n", encoding="utf-8")
    (tmp_path / "NOTES.md").write_text("See `README.md`.\n", encoding="utf-8")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "initial")

    runner = CliRunner()
    # Full check populates .dockdesk/index.sqlite
    assert runner.invoke(main, ["check", "-C", str(tmp_path)]).exit_code == 0
    assert (tmp_path / ".dockdesk" / "index.sqlite").is_file()

    with LinkStore(tmp_path) as store:
        matches = store.query_claims_for_symbol("--fast")
        assert len(matches) == 1
        assert matches[0]["doc_path"] == "README.md"
        changed_matches = store.claims_for_changed_files({"cli.py"})
        assert any(m["normalized"] == "--fast" for m in changed_matches)

    # Rename --fast -> --quick in cli.py without committing
    (tmp_path / "cli.py").write_text(
        "import click\n@click.command()\n@click.option('--quick', is_flag=True)\n"
        "def main(quick): pass\n",
        encoding="utf-8",
    )

    # dockdesk impact --since HEAD identifies README.md:--fast
    r_imp = runner.invoke(
        main, ["impact", "-C", str(tmp_path), "--since", "HEAD", "--format", "json"]
    )
    assert r_imp.exit_code == 0
    imp_data = json.loads(r_imp.output)
    assert any(
        i["doc_path"] == "README.md" and i["normalized"] == "--fast" for i in imp_data["impacted"]
    )

    # dockdesk check --since HEAD flags the impacted broken claim; the gate is
    # --fail-on warning while full-repo audit stays advisory.
    r_since = runner.invoke(
        main, ["check", "-C", str(tmp_path), "--since", "HEAD", "--fail-on", "warning"]
    )
    assert r_since.exit_code == 1
    assert "--fast not defined" in r_since.output

    # Stage cli.py and verify --staged works
    _git(tmp_path, "add", "cli.py")
    r_staged = runner.invoke(
        main, ["check", "-C", str(tmp_path), "--staged", "--fail-on", "warning"]
    )
    assert r_staged.exit_code == 1
    assert "--fast not defined" in r_staged.output


def test_github_reporter_annotations_comment_and_upsert(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n[project.scripts]\ndemo = "cli:main"\n',
        encoding="utf-8",
    )
    (tmp_path / "cli.py").write_text(
        "import click\n@click.command()\n@click.option('--fast', is_flag=True)\n"
        "def main(fast): pass\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text("Run `demo --fas`.\n", encoding="utf-8")

    comment_file = tmp_path / "pr_comment.md"
    runner = CliRunner()
    res = runner.invoke(
        main,
        [
            "check",
            "-C",
            str(tmp_path),
            "--format",
            "github",
            "--github-comment-out",
            str(comment_file),
        ],
    )
    assert res.exit_code == 0
    assert "::warning file=README.md,line=1,endLine=1,title=dockdesk (cli_flag)::" in res.output
    body = comment_file.read_text(encoding="utf-8")
    assert COMMENT_MARKER in body
    assert "```suggestion\nRun `demo --fast`.\n```" in body

    # Verify upsert_pr_comment: POST when missing, PATCH when marker exists
    class _FakeResp(io.BytesIO):
        def __enter__(self) -> _FakeResp:
            return self

        def __exit__(self, *_: object) -> None:
            return None

    requests_seen: list[tuple[str, str]] = []

    def _fake_urlopen(req: Any, timeout: int = 15) -> _FakeResp:
        requests_seen.append((req.get_method(), req.full_url))
        if req.get_method() == "GET":
            if len(requests_seen) == 1:
                return _FakeResp(b"[]")
            existing = json.dumps([{"id": 99, "body": f"{COMMENT_MARKER}\nold"}]).encode()
            return _FakeResp(existing)
        return _FakeResp(b'{"id": 100}')

    with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
        assert upsert_pr_comment("o/r", 1, body, "tok") == "created:100"
        assert upsert_pr_comment("o/r", 1, body, "tok") == "updated:99"

    assert requests_seen[1][0] == "POST"
    assert requests_seen[3][0] == "PATCH"
    assert requests_seen[3][1].endswith("/issues/comments/99")


def test_mcp_server_end_to_end_stdio(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n[project.scripts]\ndemo = "cli:main"\n',
        encoding="utf-8",
    )
    (tmp_path / "cli.py").write_text(
        "import click\n@click.command()\n@click.option('--fast', is_flag=True)\n"
        "def main(fast): pass\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text("Run `demo --fas`.\n", encoding="utf-8")

    async def _exercise() -> dict[str, Any]:
        from mcp import ClientSession
        from mcp.client.stdio import StdioServerParameters, stdio_client

        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "dockdesk", "mcp", "-C", str(tmp_path)],
        )
        async with (
            stdio_client(params) as (read_stream, write_stream),
            ClientSession(read_stream, write_stream) as session,
        ):
                await session.initialize()
                tools_res = await session.list_tools()
                tool_names = sorted(t.name for t in tools_res.tools)
                verify_res = await session.call_tool("verify_docs", {"workspace": str(tmp_path)})
                claims_res = await session.call_tool(
                    "claims_for_symbol", {"symbol_or_file": "--fas", "workspace": str(tmp_path)}
                )
                fix_res = await session.call_tool("suggest_doc_fixes", {"workspace": str(tmp_path)})
                return {
                    "tools": tool_names,
                    "verify": json.loads(verify_res.content[0].text),  # type: ignore[union-attr]
                    "claims": json.loads(claims_res.content[0].text),  # type: ignore[union-attr]
                    "fixes": json.loads(fix_res.content[0].text),  # type: ignore[union-attr]
                }

    out = asyncio.run(_exercise())
    assert out["tools"] == ["claims_for_symbol", "suggest_doc_fixes", "verify_docs"]
    assert out["verify"]["errors"] == 0
    assert out["verify"]["warnings"] == 1
    assert out["claims"]["count"] == 1
    assert out["claims"]["claims"][0]["doc_path"] == "README.md"
    assert out["fixes"]["count"] == 1
    assert out["fixes"]["suggestions"][0]["new_text"] == "--fast"
