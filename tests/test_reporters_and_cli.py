"""Snapshot and end-to-end CLI tests for check, baseline, strict mode, and formats."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from dockdesk.cli import main
from dockdesk.extract.claims import Claim
from dockdesk.models import EditSuggestion, Finding
from dockdesk.report.json_report import format_json
from dockdesk.report.sarif import format_sarif
from dockdesk.report.terminal import format_terminal


def _sample_finding() -> Finding:
    claim = Claim.create(
        kind="cli_flag",
        doc_path="README.md",
        line_start=42,
        line_end=42,
        raw_text="dockdesk --turbo",
        normalized="--turbo",
    )
    return Finding(
        claim=claim,
        status="BROKEN",
        severity="error",
        message="--turbo not defined (cli.py:88 defines --fast). did you mean --fast?",
        evidence=[("cli.py", 88)],
        suggestion=EditSuggestion(
            file="README.md",
            line_start=42,
            line_end=42,
            old_text="--turbo",
            new_text="--fast",
            description="Replace `--turbo` with `--fast`",
        ),
    )


def test_terminal_output_snapshot() -> None:
    out = format_terminal([_sample_finding()], doc_count=1, elapsed_seconds=0.12)
    assert out == (
        "README.md:42  error  cli_flag  --turbo not defined (cli.py:88 defines --fast)."
        " did you mean --fast?\n"
        "1 error(s), 0 warning(s) across 1 doc file(s) in 0.12s"
    )


def test_json_and_sarif_output_snapshots() -> None:
    finding = _sample_finding()
    data = json.loads(format_json([finding], doc_count=2, total_claims=5, elapsed_seconds=0.05))
    assert data["summary"]["errors"] == 1
    assert data["summary"]["doc_files"] == 2
    assert data["findings"][0]["kind"] == "cli_flag"
    assert data["findings"][0]["evidence"] == [{"file": "cli.py", "line": 88}]

    sarif = json.loads(format_sarif([finding]))
    assert sarif["version"] == "2.1.0"
    assert sarif["runs"][0]["tool"]["driver"]["name"] == "dockdesk"
    res = sarif["runs"][0]["results"][0]
    assert res["ruleId"] == "cli_flag"
    assert res["level"] == "error"
    assert res["locations"][0]["physicalLocation"]["region"]["startLine"] == 42


def test_cli_check_baseline_strict_and_config(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nrequires-python = ">=3.11"\n'
        '[project.scripts]\ndemo = "app:main"\n',
        encoding="utf-8",
    )
    (tmp_path / "app.py").write_text(
        "import click, os\n"
        "@click.command()\n"
        "@click.option('--fast', is_flag=True)\n"
        "@click.option('--secret', is_flag=True)\n"
        "def main(fast, secret):\n"
        "    os.getenv('DEMO_TOKEN')\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text(
        "# Demo\n\nRun `demo --turbo`.\n",
        encoding="utf-8",
    )

    runner = CliRunner()

    # Default full-repo audit is advisory: broken claims are warnings, so exit 0.
    r1 = runner.invoke(main, ["-C", str(tmp_path), "--format", "json"])
    assert r1.exit_code == 0
    p1 = json.loads(r1.output)
    assert p1["summary"]["errors"] == 0
    assert p1["summary"]["warnings"] == 1

    # Strict mode warns on undocumented --fast, --secret, and DEMO_TOKEN
    r_strict = runner.invoke(
        main, ["check", "-C", str(tmp_path), "--strict", "--fail-on", "warning", "--format", "json"]
    )
    assert r_strict.exit_code == 1
    ps = json.loads(r_strict.output)
    assert ps["summary"]["warnings"] == 4

    # Baseline snapshots findings and suppresses them on next run
    rb = runner.invoke(main, ["baseline", "-C", str(tmp_path)])
    assert rb.exit_code == 0
    assert (tmp_path / ".dockdesk-baseline.json").is_file()

    r2 = runner.invoke(main, ["check", "-C", str(tmp_path)])
    assert r2.exit_code == 0
    assert "1 baselined" in r2.output

    # --no-baseline ignores baseline (gate via --fail-on warning)
    r3 = runner.invoke(
        main, ["check", "-C", str(tmp_path), "--no-baseline", "--fail-on", "warning"]
    )
    assert r3.exit_code == 1

    # dockdesk.toml ignore_rules suppresses cli_flag
    cfg = tmp_path / "dockdesk.toml"
    cfg.write_text('ignore_rules = ["cli_flag"]\n', encoding="utf-8")
    r4 = runner.invoke(
        main,
        [
            "check",
            "-C",
            str(tmp_path),
            "--no-baseline",
            "--fail-on",
            "warning",
            "--config",
            str(cfg),
        ],
    )
    assert r4.exit_code == 0

    # Invalid path returns tool error exit code 2
    r_err = runner.invoke(main, ["check", str(tmp_path / "missing.md")])
    assert r_err.exit_code == 2
