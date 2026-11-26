"""Tests for Python, JS/TS, and Manifest fact extractors."""

from __future__ import annotations

from pathlib import Path

from dockdesk.facts.index import FactIndex


def test_python_facts_argparse_click_typer_and_env(tmp_path: Path) -> None:
    (tmp_path / "arg_cli.py").write_text(
        "import argparse, os\n"
        "parser = argparse.ArgumentParser(prog='argtool')\n"
        "parser.add_argument('--dry-run', action=argparse.BooleanOptionalAction)\n"
        "subs = parser.add_subparsers()\n"
        "subs.add_parser('deploy')\n"
        "TOKEN = os.environ.get('ARG_TOKEN')\n"
        "if 'ARG_DEBUG' in os.environ:\n"
        "    pass\n",
        encoding="utf-8",
    )
    (tmp_path / "typer_cli.py").write_text(
        "import typer\n"
        "app = typer.Typer(name='tytool')\n"
        "@app.command()\n"
        "def run_job(workers: int = typer.Option(2, '--workers')):\n"
        "    pass\n",
        encoding="utf-8",
    )

    files = [tmp_path / "arg_cli.py", tmp_path / "typer_cli.py"]
    idx = FactIndex.build(tmp_path, files)

    assert "argtool" in idx.cli_names
    assert "tytool" in idx.cli_names
    assert "--dry-run" in idx.cli_flags
    assert "--no-dry-run" in idx.cli_flags
    assert "--workers" in idx.cli_flags
    assert "deploy" in idx.cli_subcommands
    assert "run-job" in idx.cli_subcommands
    assert "ARG_TOKEN" in idx.env_vars
    assert "ARG_DEBUG" in idx.env_vars


def test_js_ts_facts_commander_yargs_env_and_config(tmp_path: Path) -> None:
    (tmp_path / "cli.ts").write_text(
        "const { PORT, API_SECRET = 'dev' } = process.env;\n"
        "const host = process.env['HOST_NAME'];\n"
        "const vite = import.meta.env.VITE_URL;\n"
        "export interface ServerConfig { port: number; logLevel: string; }\n"
        "program.option('-p, --port <n>', 'port').command('serve').version('1.0.0');\n"
        "yargs.options({ quiet: { type: 'boolean' } });\n",
        encoding="utf-8",
    )
    idx = FactIndex.build(tmp_path, [tmp_path / "cli.ts"])
    assert {"PORT", "API_SECRET", "HOST_NAME", "VITE_URL"} <= set(idx.env_vars.keys())
    assert {"--port", "--version", "--quiet"} <= set(idx.cli_flags.keys())
    assert "serve" in idx.cli_subcommands
    assert {"port", "logLevel"} <= set(idx.config_keys.keys())


def test_manifest_extractors(tmp_path: Path) -> None:
    (tmp_path / ".nvmrc").write_text("v20.11.0\n", encoding="utf-8")
    (tmp_path / ".python-version").write_text("3.12.1\n", encoding="utf-8")
    (tmp_path / "Cargo.toml").write_text(
        '[package]\nname = "rtool"\nrust-version = "1.78"\n[[bin]]\nname = "rbin"\n',
        encoding="utf-8",
    )
    (tmp_path / "go.mod").write_text("module example.com/m\ngo 1.22\n", encoding="utf-8")
    (tmp_path / "app.schema.json").write_text(
        '{"type": "object", "properties": {"server": '
        '{"properties": {"host": {"type": "string"}}}}}',
        encoding="utf-8",
    )
    wf_dir = tmp_path / ".github" / "workflows"
    wf_dir.mkdir(parents=True)
    (wf_dir / "ci.yml").write_text('python-version: ["3.11", "3.12"]\n', encoding="utf-8")

    files = [
        tmp_path / ".nvmrc",
        tmp_path / ".python-version",
        tmp_path / "Cargo.toml",
        tmp_path / "go.mod",
        tmp_path / "app.schema.json",
        wf_dir / "ci.yml",
    ]
    idx = FactIndex.build(tmp_path, files)
    assert any(f.value == "20.11.0" for f in idx.versions["node"])
    assert any(f.value == "3.12.1" for f in idx.versions["python"])
    assert any(f.value == "1.78" for f in idx.versions["rust"])
    assert any(f.value == "1.22" for f in idx.versions["go"])
    assert "rbin" in idx.cli_names
    assert "server.host" in idx.config_keys
    assert [f.value for f in idx.ci_versions["python"]] == ["3.11", "3.12"]


def test_additional_manifests_and_js_patterns(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text(
        '{"name": "@acme/mybin", "bin": "./dist/cli.js", "scripts": {"dev": "vite"}}',
        encoding="utf-8",
    )
    (tmp_path / "setup.py").write_text(
        "setup(name='x', python_requires='>=3.10', "
        "entry_points={'console_scripts': ['xcli=x.cli:main']})\n",
        encoding="utf-8",
    )
    (tmp_path / "setup.cfg").write_text("[options]\npython_requires = >=3.10\n", encoding="utf-8")
    (tmp_path / "Makefile").write_text(
        "%.o: %.c\n\tcc -c $<\nbuild:\n\techo hi\n", encoding="utf-8"
    )
    (tmp_path / "cli.mjs").write_text(
        "import { parseArgs } from 'node:util';\n"
        "parseArgs({ options: { color: { type: 'boolean' } } });\n"
        "program.option('verbose', 'v').allowUnknownOption();\n"
        "const x = process.env.MJS_VAR;\n",
        encoding="utf-8",
    )

    files = [
        tmp_path / "package.json",
        tmp_path / "setup.py",
        tmp_path / "setup.cfg",
        tmp_path / "Makefile",
        tmp_path / "cli.mjs",
    ]
    idx = FactIndex.build(tmp_path, files)
    assert "mybin" in idx.cli_names
    assert "xcli" in idx.cli_names
    assert "dev" in idx.scripts
    assert idx.make_has_wildcard is True
    assert "--color" in idx.cli_flags
    assert "--verbose" in idx.cli_flags
    assert idx.cli_allow_unknown is True
    assert "MJS_VAR" in idx.env_vars
