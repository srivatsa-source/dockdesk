"""Post-gate remediation regression tests (steps 1-4)."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from click.testing import CliRunner

from dockdesk.cli import main
from dockdesk.config import DockDeskConfig
from dockdesk.discovery import Discovery
from dockdesk.extract.claims import Claim
from dockdesk.extract.markdown import extract_claims_from_file
from dockdesk.facts.index import FactIndex
from dockdesk.verify.engine import VerifyResult, verify_claims

ROOT = Path(__file__).resolve().parents[1]


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        env=dict(os.environ),
        check=True,
        capture_output=True,
        text=True,
    )


def _rev(cwd: Path, ref: str = "HEAD") -> str:
    proc = subprocess.run(
        ["git", "rev-parse", ref],
        cwd=str(cwd),
        env=dict(os.environ),
        check=True,
        capture_output=True,
        text=True,
    )
    return proc.stdout.strip()


def _init_git_repo(root: Path) -> None:
    _git(root, "init")
    _git(root, "config", "user.email", "test@example.com")
    _git(root, "config", "user.name", "Tester")


def _run_repo(root: Path) -> VerifyResult:
    cfg = DockDeskConfig()
    disc = Discovery(root, respect_gitignore=cfg.respect_gitignore).discover()
    idx = FactIndex.build(root, disc.code_files, extra_cli_names=cfg.cli_names)
    claims: list[Claim] = []
    for doc in disc.doc_files:
        claims.extend(extract_claims_from_file(doc, root, cli_names=idx.cli_names))
    return verify_claims(claims, idx, config=cfg)


def test_action_and_precommit_default_fail_on_never() -> None:
    action = (ROOT / "action.yml").read_text(encoding="utf-8")
    hook = (ROOT / ".pre-commit-hooks.yaml").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")

    assert "default: 'never'" in action
    assert "FAIL_ON=never" in action
    assert "FAIL_ON=warning" not in action
    assert "FAIL_ON=error" not in action
    assert "entry: dockdesk check --staged --fail-on never" in hook
    assert "working gate" not in readme
    assert "--fail-on never" in readme


def test_cli_since_and_staged_are_advisory_by_default(tmp_path: Path) -> None:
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
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "initial")
    (tmp_path / "cli.py").write_text(
        "import click\n@click.command()\n@click.option('--quick', is_flag=True)\n"
        "def main(quick): pass\n",
        encoding="utf-8",
    )

    runner = CliRunner()
    since = runner.invoke(
        main, ["check", "-C", str(tmp_path), "--since", "HEAD", "--format", "json"]
    )
    assert since.exit_code == 0
    assert json.loads(since.output)["summary"]["warnings"] == 1

    _git(tmp_path, "add", "cli.py")
    staged = runner.invoke(
        main, ["check", "-C", str(tmp_path), "--staged", "--format", "json"]
    )
    assert staged.exit_code == 0
    assert json.loads(staged.output)["summary"]["warnings"] == 1


def test_version_requires_project_subject_near_miss_and_tp(tmp_path: Path) -> None:
    """TUNED near-miss fix: only project-subject version claims are verified."""
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nrequires-python = ">=3.10"\n',
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text(
        "Only if the target versions are all Python 3.5 or higher:\n"
        "Requires Python 3.9+.\n"
        "Supports Python 3.8+.\n",
        encoding="utf-8",
    )
    res = _run_repo(tmp_path)
    broken = [f.claim.normalized for f in res.findings if f.claim.kind == "version"]
    assert "python:>=3.5" not in broken
    assert "python:>=3.9" in broken
    assert "python:>=3.8" in broken
    non_project = [
        f
        for f in res.all_outcomes
        if f.claim.normalized == "python:>=3.5" and f.status == "UNVERIFIABLE"
    ]
    assert len(non_project) == 1
    assert "subject" in non_project[0].message


def test_cli_command_external_binary_and_migration_skip_near_miss_and_tp(
    tmp_path: Path,
) -> None:
    """TUNED near-miss fix: external runner binaries and migration docs are skipped."""
    (tmp_path / "package.json").write_text(
        '{"name": "app", "scripts": {"build": "vite build"}}\n',
        encoding="utf-8",
    )
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "guide.md").write_text(
        "Run `pnpm drizzle-kit generate`.\n\n## Migration from v1\n\nRun `npm run old-script`.\n",
        encoding="utf-8",
    )
    (tmp_path / "docs" / "migration-guide.md").write_text(
        "Run `npm run removed-script`.\n",
        encoding="utf-8",
    )
    (tmp_path / "docs" / "tutorial.md").write_text(
        "Run `npm run tutorial-missing`.\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text(
        "Run `npm run missing-script` and `pnpm drizzle-kit generate`.\n",
        encoding="utf-8",
    )
    res = _run_repo(tmp_path)
    broken = {(f.claim.kind, f.claim.normalized) for f in res.findings}
    assert broken == {("cli_command", "npm run missing-script")}
    external = [
        f
        for f in res.all_outcomes
        if f.claim.normalized == "pnpm drizzle-kit" and f.status == "UNVERIFIABLE"
    ]
    assert external


def test_env_var_symbol_permutation_suggestion_near_miss_and_tp(tmp_path: Path) -> None:
    """TUNED near-miss fix: token-set match beats edit distance for env vars."""
    (tmp_path / "app.py").write_text(
        "import os\nos.getenv('FORCE_COLOR')\nos.getenv('CLICOLOR_FORCE')\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text(
        "Respects the `CLIFORCE_COLOR` environment variable.\n",
        encoding="utf-8",
    )
    res = _run_repo(tmp_path)
    findings = [f for f in res.findings if f.claim.kind == "env_var"]
    assert [f.claim.normalized for f in findings] == ["CLIFORCE_COLOR"]
    assert findings[0].suggestion is not None
    assert findings[0].suggestion.new_text == "CLICOLOR_FORCE"


def test_cli_flag_token_permutation_suggestion_near_miss_and_tp(tmp_path: Path) -> None:
    """TUNED near-miss fix: token-set match beats edit distance for CLI flags."""
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n[project.scripts]\ndemo = "cli:main"\n',
        encoding="utf-8",
    )
    (tmp_path / "cli.py").write_text(
        "import click\n@click.command()\n@click.option('--color-force', is_flag=True)\n"
        "def main(color_force): pass\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text("Run `demo --force-color`.\n", encoding="utf-8")
    res = _run_repo(tmp_path)
    findings = [f for f in res.findings if f.claim.kind == "cli_flag"]
    assert [f.claim.normalized for f in findings] == ["--force-color"]
    assert findings[0].suggestion is not None
    assert findings[0].suggestion.new_text == "--color-force"


def _since_json(tmp_path: Path, ref: str = "HEAD") -> dict:
    runner = CliRunner()
    res = runner.invoke(
        main, ["check", "-C", str(tmp_path), "--since", ref, "--format", "json"]
    )
    assert res.exit_code == 0, res.output
    return json.loads(res.output)


def test_diff_since_flag_rename_suggestion_and_no_preexisting(
    tmp_path: Path, monkeypatch
) -> None:
    _init_git_repo(tmp_path)
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n[project.scripts]\ndemo = "cli:main"\n',
        encoding="utf-8",
    )
    (tmp_path / "cli.py").write_text(
        "import click\n@click.command()\n@click.option('--fast', is_flag=True)\n"
        "@click.option('--keep', is_flag=True)\n"
        "def main(fast, keep): pass\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text("Run `demo --fast --keep`.\n", encoding="utf-8")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "guide.md").write_text(
        "Pre-existing stale reference `demo --preexisting`.\n", encoding="utf-8"
    )
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "initial")

    (tmp_path / "cli.py").write_text(
        "import click\n@click.command()\n@click.option('--quick', is_flag=True)\n"
        "@click.option('--keep', is_flag=True)\n"
        "def main(quick, keep): pass\n",
        encoding="utf-8",
    )

    # Diff-driven mode must not build a FactIndex.
    def _boom(*args, **kwargs):
        raise AssertionError("FactIndex.build must not be called in --since mode")

    monkeypatch.setattr(FactIndex, "build", staticmethod(_boom))
    data = _since_json(tmp_path)
    findings = data["findings"]
    assert [f["normalized"] for f in findings] == ["--fast"]
    f = findings[0]
    assert f["kind"] == "cli_flag"
    assert f["severity"] == "warning"
    assert f["doc_path"] == "README.md"
    assert f["line_start"] == 1
    assert f["message"] == (
        "this change removed --fast (cli.py:3); README.md:1 still references it"
    )
    assert f["suggestion"]["new_text"] == "--quick"
    assert "preexisting" not in json.dumps(data)


def test_diff_since_deleted_and_renamed_paths_with_links(tmp_path: Path) -> None:
    _init_git_repo(tmp_path)
    old_doc = tmp_path / "docs" / "api-reference" / "create-ai.mdx"
    old_doc.parent.mkdir(parents=True)
    old_doc.write_text("# createAI\n", encoding="utf-8")
    obsolete = tmp_path / "docs" / "api-reference" / "obsolete.mdx"
    obsolete.write_text("# obsolete\n", encoding="utf-8")
    guide = tmp_path / "docs" / "api-reference.mdx"
    guide.write_text(
        "See [createAI](./api-reference/create-ai) and "
        "[obsolete](./api-reference/obsolete).\n",
        encoding="utf-8",
    )
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "initial")
    initial = _rev(tmp_path)

    new_dir = tmp_path / "docs" / "api-reference" / "generative-ui"
    new_dir.mkdir(parents=True)
    new_doc = new_dir / "create-ai.mdx"
    old_doc.rename(new_doc)
    obsolete.unlink()
    (tmp_path / "docs" / "updated.md").write_text(
        "See [createAI](./api-reference/generative-ui/create-ai).\n", encoding="utf-8"
    )
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-m", "move api refs")

    data = _since_json(tmp_path, initial)
    findings = {f["normalized"]: f for f in data["findings"]}
    old_path = "docs/api-reference/create-ai.mdx"
    del_path = "docs/api-reference/obsolete.mdx"
    assert old_path in findings
    assert del_path in findings
    renamed = findings[old_path]
    assert renamed["kind"] == "link"
    assert renamed["line_start"] == 1
    assert "this change removed " + old_path in renamed["message"]
    assert "docs/api-reference.mdx:1 still references it" in renamed["message"]
    assert renamed["suggestion"]["new_text"] == "./api-reference/generative-ui/create-ai"
    deleted = findings[del_path]
    assert deleted["kind"] == "link"
    assert "docs/api-reference.mdx:1 still references it" in deleted["message"]
    assert deleted["suggestion"] is None
    assert not any(f["doc_path"] == "docs/updated.md" for f in data["findings"])


def test_diff_since_version_env_and_manifests(tmp_path: Path) -> None:
    _init_git_repo(tmp_path)
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nrequires-python = ">=3.7"\n'
        '[project.scripts]\ndemo = "cli:main"\n',
        encoding="utf-8",
    )
    (tmp_path / "package.json").write_text(
        json.dumps(
            {
                "name": "demo",
                "scripts": {"build": "vite build", "old-script": "echo old"},
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (tmp_path / "Makefile").write_text(
        "init:\n\techo init\n\nbuild:\n\techo build\n", encoding="utf-8"
    )
    (tmp_path / "app.py").write_text(
        "import os\nOLD_API_KEY = os.getenv('OLD_API_KEY')\n"
        "STILL_USED = os.getenv('STILL_USED')\n",
        encoding="utf-8",
    )
    (tmp_path / "other.py").write_text(
        "import os\nSTILL_USED = os.getenv('STILL_USED')\n", encoding="utf-8"
    )
    (tmp_path / "README.md").write_text(
        "Requires Python 3.7+.\n"
        "Set `OLD_API_KEY` and `STILL_USED`.\n"
        "Run `npm run old-script` and `npm run build`.\n"
        "Run `make init` and `make build`.\n",
        encoding="utf-8",
    )
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "initial")
    initial = _rev(tmp_path)

    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nrequires-python = ">=3.8"\n'
        '[project.scripts]\ndemo = "cli:main"\n',
        encoding="utf-8",
    )
    (tmp_path / "package.json").write_text(
        json.dumps(
            {
                "name": "demo",
                "scripts": {"build": "vite build", "new-script": "echo new"},
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (tmp_path / "Makefile").write_text(
        "install:\n\techo install\n\nbuild:\n\techo build\n", encoding="utf-8"
    )
    (tmp_path / "app.py").write_text(
        "import os\nNEW_API_KEY = os.getenv('NEW_API_KEY')\n", encoding="utf-8"
    )
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-m", "upgrade")

    data = _since_json(tmp_path, initial)
    by_token = {f["normalized"]: f for f in data["findings"]}
    assert set(by_token) == {"Python >=3.7", "OLD_API_KEY", "old-script", "init"}
    assert by_token["Python >=3.7"]["kind"] == "version"
    assert by_token["Python >=3.7"]["suggestion"]["new_text"] == "3.8"
    assert "pyproject.toml:3" in by_token["Python >=3.7"]["message"]
    assert "README.md:1 still references it" in by_token["Python >=3.7"]["message"]
    env = by_token["OLD_API_KEY"]
    assert env["kind"] == "env_var"
    assert env["line_start"] == 2
    assert env["suggestion"]["new_text"] == "NEW_API_KEY"
    assert "STILL_USED" not in by_token
    script = by_token["old-script"]
    assert script["kind"] == "cli_command"
    assert script["line_start"] == 3
    assert script["suggestion"]["new_text"] == "new-script"
    target = by_token["init"]
    assert target["kind"] == "cli_command"
    assert target["line_start"] == 4
    assert target["suggestion"]["new_text"] == "install"
    assert "Makefile:1" in target["message"]


def test_diff_since_lockfile_and_package_manager_transition(tmp_path: Path) -> None:
    _init_git_repo(tmp_path)
    (tmp_path / "package.json").write_text('{"name": "demo"}\n', encoding="utf-8")
    (tmp_path / "package-lock.json").write_text('{"lockfileVersion": 3}\n', encoding="utf-8")
    (tmp_path / "README.md").write_text(
        "Run `npm install` after updating `package-lock.json`.\n", encoding="utf-8"
    )
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "npm project")
    initial = _rev(tmp_path)

    (tmp_path / "package-lock.json").unlink()
    (tmp_path / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n", encoding="utf-8")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-m", "switch to pnpm")

    data = _since_json(tmp_path, initial)
    by_token = {f["normalized"]: f for f in data["findings"]}
    assert "package-lock.json" in by_token
    assert by_token["package-lock.json"]["kind"] == "file_path"
    assert "npm" in by_token
    npm_finding = by_token["npm"]
    assert npm_finding["line_start"] == 1
    assert "this change removed npm " in npm_finding["message"]
    assert npm_finding["suggestion"]["new_text"] == "pnpm"
