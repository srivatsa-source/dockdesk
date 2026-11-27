"""Stage 4 regression tests: verify each FP fix avoids near-miss FPs while preserving TPs."""

from __future__ import annotations

from pathlib import Path

from dockdesk.config import DockDeskConfig
from dockdesk.discovery import Discovery
from dockdesk.extract.claims import Claim
from dockdesk.extract.markdown import extract_claims_from_file
from dockdesk.facts.index import FactIndex
from dockdesk.verify.engine import VerifyResult, verify_claims


def _run_repo(
    root: Path, config: DockDeskConfig | None = None, strict: bool = False
) -> VerifyResult:
    cfg = config or DockDeskConfig()
    disc = Discovery(root, respect_gitignore=cfg.respect_gitignore).discover()
    idx = FactIndex.build(root, disc.code_files, extra_cli_names=cfg.cli_names)
    claims: list[Claim] = []
    for doc in disc.doc_files:
        claims.extend(extract_claims_from_file(doc, root, cli_names=idx.cli_names))
    return verify_claims(claims, idx, config=cfg, strict=strict)


def test_config_key_avoids_generic_payload_overlap_keeps_explicit_config(tmp_path: Path) -> None:
    (tmp_path / "models.py").write_text(
        "class RunOptions:\n    name: str\n    type: str\n\n"
        "class AppConfig:\n    timeout: int = 30\n    retries: int = 3\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text(
        "```json\n"
        '{"name": "tool", "type": "custom", "extra_field": true}\n'
        "```\n\n"
        "Project config (`dockdesk.toml`):\n\n"
        "```toml\n"
        "timeout = 10\n"
        "retires = 1\n"
        "```\n",
        encoding="utf-8",
    )
    res = _run_repo(tmp_path)
    broken = [f.claim.normalized for f in res.findings if f.claim.kind == "config_key"]
    assert broken == ["retires"]


def test_cli_command_and_flag_regressions(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "mycli"\n[project.scripts]\nmycli = "cli:main"\n',
        encoding="utf-8",
    )
    (tmp_path / "cli.py").write_text(
        "import click\n\n"
        "@click.group()\n"
        "def main(): pass\n\n"
        "@main.group()\n"
        "@click.option('--verbose', is_flag=True)\n"
        "def logs(): pass\n\n"
        "@logs.command()\n"
        "@click.option('--model', '-m', envvar='MYCLI_MODEL')\n"
        "def tail(model): pass\n",
        encoding="utf-8",
    )
    (tmp_path / "package.json").write_text(
        '{"name": "app", "scripts": {"build": "vite"}, "devDependencies": {"tsx": "^4.0"}}\n',
        encoding="utf-8",
    )
    (tmp_path / ".github" / "scripts").mkdir(parents=True)
    (tmp_path / ".github" / "scripts" / "health.py").write_text(
        "import argparse\np = argparse.ArgumentParser()\n"
        "s = p.add_subparsers()\ns.add_parser('internal')\n",
        encoding="utf-8",
    )
    (tmp_path / "CHANGELOG.md").write_text(
        "## v0.1\nRemoved `mycli legacy-sub` and `--old-flag`.\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text(
        "```bash\n"
        "mycli -m turbo 'fun facts about otters'\n"
        "mycli logs --verbose\n"
        "mycli python -m pip install --index-url https://pypi.org/simple\n"
        "pnpm pkg get version\n"
        "pnpm tsx src/run.ts\n"
        "mycli nonexistent\n"
        "npm run missing-script\n"
        "```\n",
        encoding="utf-8",
    )
    res = _run_repo(tmp_path)
    broken = {(f.claim.kind, f.claim.normalized) for f in res.findings}
    assert broken == {
        ("cli_command", "mycli nonexistent"),
        ("cli_command", "npm run missing-script"),
    }


def test_typer_annotated_and_argparse_choices_subcommands(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "pax"\n[project.scripts]\npax = "pax:main"\n',
        encoding="utf-8",
    )
    (tmp_path / "pax.py").write_text(
        "from typing import Annotated\n"
        "import argparse, typer\n\n"
        "app = typer.Typer()\n\n"
        "@app.command()\n"
        "def install(name: Annotated[str, typer.Option('--name', '-n')] = 'x'): pass\n\n"
        "p = argparse.ArgumentParser()\n"
        "p.add_argument('command', choices=('config', 'plugins'))\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text(
        "`pax install --name demo` and `pax config` and `pax bogus-sub` and `pax install --bad`.\n",
        encoding="utf-8",
    )
    res = _run_repo(tmp_path)
    broken = {(f.claim.kind, f.claim.normalized) for f in res.findings}
    assert broken == {("cli_command", "pax bogus-sub"), ("cli_flag", "--bad")}


def test_env_var_indirection_negation_table_and_shell_locals(tmp_path: Path) -> None:
    (tmp_path / "cfg.py").write_text(
        "import os\n"
        "ENV_APP_DIR = 'APP_CONFIG_DIR'\n"
        "def get_dir():\n"
        "    return os.environ.get(ENV_APP_DIR)\n"
        "FORCE = os.getenv('FORCE_COLOR')\n",
        encoding="utf-8",
    )
    (tmp_path / "provider.ts").write_text(
        "export const cfg = { environmentVariableName: 'PERPLEXITY_API_KEY' };\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text(
        "Uses `APP_CONFIG_DIR`, `PERPLEXITY_API_KEY`, `LC_COLLATE`, `NO_COLOR`.\n"
        "There is no `NONEXISTENT_LEGACY_ENV` variable.\n\n"
        "| Code | Meaning |\n|---|---|\n| `METHOD_NOT_SUPPORTED` | Error |\n\n"
        "```bash\n"
        "SERVER_PID=$!\n"
        "MARK=1\n"
        "```\n\n"
        "Env typo: set `CLIFORCE_COLOR` in your shell.\n",
        encoding="utf-8",
    )
    res = _run_repo(tmp_path)
    broken = [f for f in res.findings if f.claim.kind == "env_var"]
    assert [f.claim.normalized for f in broken] == ["CLIFORCE_COLOR"]


def test_file_path_monorepo_tilde_tutorial_and_broken_tp(tmp_path: Path) -> None:
    (tmp_path / "packages" / "core" / "runtime").mkdir(parents=True)
    (tmp_path / "packages" / "core" / "runtime" / "process.py").write_text(
        "x = 1\n", encoding="utf-8"
    )
    (tmp_path / "README.md").write_text(
        "Edit `~/.config/app.json` or `~/main-local.js`.\n"
        "Filter `|example.com/main.js|~/main-local.js` or `example.com/static/a.js`.\n"
        "Create a new file `app/api/chat/route.ts` in your app.\n"
        "Monorepo subpath: `runtime/process.py`.\n"
        "Broken path: `packages/core/runtime/missing.py`.\n",
        encoding="utf-8",
    )
    res = _run_repo(tmp_path)
    broken = [f.claim.normalized for f in res.findings if f.claim.kind == "file_path"]
    assert broken == ["packages/core/runtime/missing.py"]


def test_link_includes_i18n_numeric_mdx_and_broken_anchor_tp(tmp_path: Path) -> None:
    (tmp_path / "mkdocs.yml").write_text("site_name: Demo\n", encoding="utf-8")
    (tmp_path / "skills").mkdir()
    (tmp_path / "skills" / "inc.md").write_text("## Included Section\n", encoding="utf-8")
    (tmp_path / "docs" / "ja").mkdir(parents=True)
    (tmp_path / "docs" / "ref").mkdir(parents=True)
    (tmp_path / "docs" / "ref" / "guide.md").write_text("# Guide\n", encoding="utf-8")
    (tmp_path / "docs" / "15-tools.mdx").write_text("# Tools\n", encoding="utf-8")
    (tmp_path / "docs" / "main.md").write_text(
        "# Main\n\n<!--@include: ../skills/inc.md#included-section-->\n"
        "[Inc](#included-section)\n"
        "[Num](./tools)\n"
        "[GenAPI](api/types.md)\n"
        "[Broken](#missing-heading)\n",
        encoding="utf-8",
    )
    (tmp_path / "docs" / "ja" / "index.md").write_text("[Ref](../ref/guide.md)\n", encoding="utf-8")

    res = _run_repo(tmp_path)
    broken = [f.claim.normalized for f in res.findings if f.claim.kind == "link"]
    assert broken == ["#missing-heading"]


def test_version_prose_dev_pins_major_only_and_broken_tp(tmp_path: Path) -> None:
    (tmp_path / ".python-version").write_text("3.15\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nrequires-python = ">=3.8.0"\n',
        encoding="utf-8",
    )
    (tmp_path / "package.json").write_text(
        '{"name": "demo", "engines": {"node": "^22.13.0"}}\n',
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text(
        "Requires Python 3.8+.\n"
        "Every package requires Node 22 or later; Node.js 18 and earlier are not supported.\n"
        "Requires Node 20+ for this legacy runner.\n",
        encoding="utf-8",
    )
    res = _run_repo(tmp_path)
    broken = [f.claim.normalized for f in res.findings if f.claim.kind == "version"]
    assert broken == ["node:>=20"]


def test_strict_skips_non_product_ci_env_and_prose_flags(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "t"\n[project.scripts]\nt = "app:main"\n',
        encoding="utf-8",
    )
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_helper.py").write_text(
        "import os\nos.getenv('TEST_ONLY_ENV')\n", encoding="utf-8"
    )
    (tmp_path / "app.py").write_text(
        "import click, os\n"
        "@click.command()\n"
        "@click.option('--verbose', is_flag=True)\n"
        "@click.option('--hidden-flag', is_flag=True)\n"
        "def main(verbose, hidden_flag):\n"
        "    os.getenv('GITHUB_RUN_ID')\n"
        "    os.getenv('REAL_SECRET_ENV')\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text("Options:\n- `--verbose`: be loud\n", encoding="utf-8")
    res = _run_repo(tmp_path, strict=True)
    warn_norms = {f.claim.normalized for f in res.findings if f.severity == "warning"}
    assert warn_norms == {"--hidden-flag", "REAL_SECRET_ENV"}


def test_cross_provider_env_dir_paths_and_click_helper_options(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "pax"\n[project.scripts]\npax = "pax:main"\n',
        encoding="utf-8",
    )
    (tmp_path / "pax.py").write_text(
        "import click, os\n"
        "def schema_option(fn):\n"
        "    return click.option('--schema', help='schema')(fn)\n"
        "@click.command()\n"
        "@schema_option\n"
        "def main(dyn_key: str):\n"
        "    os.getenv('GRAIN_ACCESS_TOKEN')\n"
        "    os.environ.get(dyn_key)\n",
        encoding="utf-8",
    )
    (tmp_path / "examples" / "stories" / "oauth").mkdir(parents=True)
    (tmp_path / "examples" / "stories" / "oauth" / "README.md").write_text(
        "# OAuth\n", encoding="utf-8"
    )
    (tmp_path / "examples" / "stories" / "bearer").mkdir(parents=True)
    (tmp_path / "examples" / "stories" / "bearer" / "README.md").write_text(
        "See sibling `oauth/` and user dotdir `.clai/settings.json`.\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text(
        "Use `pax --schema s.json` in a `Pax session`.\n"
        "Set `DAY_AI_ACCESS_TOKEN` or `GRAIN_ACCESS_TOKEN` env var.\n"
        "Env var typo: `GRAIN_ACCES_TOKEN`.\n",
        encoding="utf-8",
    )
    res = _run_repo(tmp_path)
    broken = {(f.claim.kind, f.claim.normalized) for f in res.findings}
    assert broken == {("env_var", "GRAIN_ACCES_TOKEN")}


def test_vitepress_collapsed_slug_and_doc_site_engines(tmp_path: Path) -> None:
    (tmp_path / ".vitepress").mkdir()
    (tmp_path / "package.json").write_text(
        '{"name": "root", "engines": {"node": ">=20"}}\n', encoding="utf-8"
    )
    (tmp_path / "services" / "site" / "docs").mkdir(parents=True)
    (tmp_path / "services" / "site" / "package.json").write_text(
        '{"name": "docs-site", "engines": {"node": ">=24"}}\n', encoding="utf-8"
    )
    (tmp_path / "services" / "site" / "docs" / "guide.md").write_text(
        "# Client & Dispatch\n\n"
        "Requires Node.js 22 or later.\n"
        "[Valid](#client-dispatch)\n"
        "[Broken](#missing-section)\n",
        encoding="utf-8",
    )
    res = _run_repo(tmp_path)
    broken = {(f.claim.kind, f.claim.normalized) for f in res.findings}
    assert broken == {("link", "#missing-section")}


def test_generic_filename_parent_mismatch_and_deep_subpackage_version(tmp_path: Path) -> None:
    (tmp_path / ".opencode" / "skills" / "unit-tests").mkdir(parents=True)
    (tmp_path / ".opencode" / "skills" / "unit-tests" / "SKILL.md").write_text(
        "# Unit tests\n", encoding="utf-8"
    )
    (tmp_path / "packages" / "data" / "app").mkdir(parents=True)
    (tmp_path / "packages" / "data" / "app" / "package.json").write_text(
        '{"name": "app", "engines": {"node": ">=24"}}\n', encoding="utf-8"
    )
    (tmp_path / "README.md").write_text(
        "Create `.opencode/skills/git-release/SKILL.md`.\n"
        "Requires Node.js 22 or later.\n",
        encoding="utf-8",
    )
    res = _run_repo(tmp_path)
    assert res.findings == []


def test_dollar_prefixed_env_var_requires_env_context(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text(
        "import os\nos.getenv('APP_CONFIG_DIR')\n", encoding="utf-8"
    )
    (tmp_path / "README.md").write_text(
        "Set the `$APP_CONFIG_DIR` environment variable.\n"
        "Or set the `$APP_CONFIG_PATH` environment variable.\n"
        "Shell note: `$SHELL_TMP_VAR` without context is ignored.\n",
        encoding="utf-8",
    )
    res = _run_repo(tmp_path)
    broken = {(f.claim.kind, f.claim.normalized) for f in res.findings}
    assert broken == {("env_var", "APP_CONFIG_PATH")}




