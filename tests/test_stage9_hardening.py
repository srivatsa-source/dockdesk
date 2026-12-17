"""Stage 9 hardening tests: held-out fixes, code-side decoys, and >90% coverage."""

from __future__ import annotations

import contextlib
import subprocess
from pathlib import Path

from dockdesk.cli import main
from dockdesk.discovery import Discovery
from dockdesk.extract.markdown import extract_claims_from_file
from dockdesk.facts.index import FactIndex
from dockdesk.facts.js_facts import extract_js_facts
from dockdesk.facts.python_facts import extract_python_facts
from dockdesk.facts.treesitter import iter_nodes, parse_source, strip_quotes
from dockdesk.store import LinkStore
from dockdesk.verify.engine import verify_claims


def _check(root: Path, *, strict: bool = False):
    disc = Discovery(root).discover()
    idx = FactIndex.build(root, disc.code_files)
    claims = []
    for doc in disc.doc_files:
        claims.extend(extract_claims_from_file(doc, root, cli_names=idx.cli_names))
    return verify_claims(claims, idx, strict=strict, precomputed_paths=disc.all_rel_paths)


def test_rst_blocks_named_refs_env_flags_and_changelog_skip(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n[project.scripts]\ndemo = "demo:cli"\n',
        encoding="utf-8",
    )
    (tmp_path / "demo.py").write_text(
        "import click, os\n"
        "@click.command()\n"
        "@click.option('--verbose', is_flag=True)\n"
        "def cli():\n"
        "    os.getenv('DEMO_ACTIVE_KEY')\n",
        encoding="utf-8",
    )
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "real.txt").write_text("ok\n", encoding="utf-8")
    (tmp_path / "docs" / "guide.rst").write_text(
        "Guide\n"
        "=====\n\n"
        "See `External Guide <contrib_>`_ and `Missing <missing.rst>`_.\n"
        "Use ``demo --verbose`` or ``demo`` with ``--bogus``.\n"
        "Read ``$DEMO_ACTIVE_KEY`` env var and stale ``$DEMO_MISSING_KEY`` env var.\n"
        "You would create a file in ``templates/custom.html`` and check ``docs/real.txt``.\n\n"
        ".. code-block:: bash\n"
        "   :linenos:\n\n"
        "   $ demo --unknown-rst-flag\n\n"
        "Run it like this::\n\n"
        "   $ export DEMO_LITERAL_MISSING=1\n"
        "   python -m pip install demo\n\n"
        ".. code-block:: json\n\n"
        '   {"unused_cfg_key": 1}\n',
        encoding="utf-8",
    )
    (tmp_path / "docs" / "changelog.rst").write_text(
        "Changelog\n=========\n\nRequires Python 3.6 and ``--old-removed``.\n",
        encoding="utf-8",
    )
    res = _check(tmp_path)
    broken = {(f.claim.kind, f.claim.normalized) for f in res.findings}
    assert ("link", "contrib_") not in broken
    assert ("link", "missing.rst") in broken
    assert ("cli_flag", "--bogus") in broken
    assert ("cli_flag", "--unknown-rst-flag") in broken
    assert ("env_var", "DEMO_MISSING_KEY") in broken
    assert ("env_var", "DEMO_LITERAL_MISSING") in broken
    assert ("version", "python:>=3.6") not in broken


def test_hugo_shortcodes_shell_comments_and_script_env(tmp_path: Path) -> None:
    (tmp_path / "Makefile").write_text("build:\n\techo building\n", encoding="utf-8")
    (tmp_path / "package.json").write_text(
        '{"name": "app", "scripts": {"lint": "eslint ."}}\n', encoding="utf-8"
    )
    (tmp_path / "app.py").write_text("import os\nos.getenv('REAL_APP_VAR')\n", encoding="utf-8")
    (tmp_path / "examples" / "addons").mkdir(parents=True)
    (tmp_path / "examples" / "addons" / "ok.py").write_text("# ok\n", encoding="utf-8")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "overview.md").write_text(
        "# Overview\n\n"
        '{{< example src="examples/addons/ok.py" lang="py" >}}\n'
        '{{< example src="examples/addons/missing.py" lang="py" >}}\n'
        '{{< readfile file="/generated/api/foo.html" >}}\n\n'
        "```sh\n"
        "make # build binary\n"
        "make build # comment stays ignored\n"
        "RUNTIME=node ./bench.sh\n"
        "OUTPUT=$(node script.js)\n"
        "npm WARN deprecated pkg@1.0.0\n"
        "yarn global list pkg\n"
        "```\n\n"
        "Create the following directory\n"
        "structure: `pkg/cmd/boom/`.\n",
        encoding="utf-8",
    )
    res = _check(tmp_path)
    broken = {(f.claim.kind, f.claim.normalized) for f in res.findings}
    assert broken == {("file_path", "examples/addons/missing.py")}


def test_setup_cfg_click_option_class_yargs_boolean_and_scoped_bin(tmp_path: Path) -> None:
    (tmp_path / "setup.cfg").write_text(
        "[metadata]\nname = demo\n[options]\npython_requires = >=3.10\n"
        "[options.entry_points]\nconsole_scripts =\n    myhttp = demo.cli:main\n",
        encoding="utf-8",
    )
    (tmp_path / "demo").mkdir()
    (tmp_path / "demo" / "cli.py").write_text(
        "import click\n"
        "_dbg = click.Option(['--debug/--no-debug'], help='debug')\n"
        "@click.command()\n"
        "@click.option('--verbose', is_flag=True)\n"
        "def main(): pass\n",
        encoding="utf-8",
    )
    (tmp_path / "package.json").write_text(
        '{"name": "monorepo", "devDependencies": {"@tauri-apps/cli": "^2.0.0"}}\n',
        encoding="utf-8",
    )
    (tmp_path / "cli.js").write_text(
        "yargs\n"
        "  .option('start', { type: 'boolean', default: true })\n"
        "  .options({ color: { type: 'boolean' } })\n"
        "  .parseArgs({ options: { silent: { type: 'boolean' } } });\n"
        "const { API_HOST, PORT = '80' } = process.env;\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text(
        "```bash\n"
        "myhttp --debug --no-debug --start --no-start --color --no-color --silent\n"
        "bun tauri icon\n"
        "```\n"
        "Set `API_HOST` and `PORT` env vars.\n",
        encoding="utf-8",
    )
    res = _check(tmp_path)
    assert res.findings == []


def test_nested_lockfile_ancestor_scoping_and_large_bun_lock(tmp_path: Path) -> None:
    # Oversized (>512KB) root bun.lock must still be discovered and scope root agent files.
    (tmp_path / "bun.lock").write_text("// " + ("x" * 600_000) + "\n", encoding="utf-8")
    (tmp_path / "package.json").write_text(
        '{"name": "root", "scripts": {"cli": "bun run cli.ts"}}\n', encoding="utf-8"
    )
    (tmp_path / "apps" / "sub").mkdir(parents=True)
    (tmp_path / "apps" / "sub" / "package-lock.json").write_text("{}\n", encoding="utf-8")
    (tmp_path / "apps" / "sub" / "AGENTS.md").write_text(
        "```bash\nbun run cli\n```\n", encoding="utf-8"
    )
    (tmp_path / "AGENTS.md").write_text("```bash\nbun run cli\n```\n", encoding="utf-8")
    res = _check(tmp_path)
    assert [
        (f.claim.doc_path, f.message) for f in res.findings if "lockfile" in f.message
    ] == [
        (
            "apps/sub/AGENTS.md",
            "agent file uses `bun`, but repository lockfile "
            "`apps/sub/package-lock.json` uses `npm`",
        )
    ]


def test_code_side_decoys_in_comments_and_strings_still_flagged(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "tool"\n[project.scripts]\ntool = "tool:main"\n',
        encoding="utf-8",
    )
    (tmp_path / "package.json").write_text(
        '{"name": "tool", "scripts": {"build": "echo ok"}}\n', encoding="utf-8"
    )
    (tmp_path / "tool.py").write_text(
        "import click, os\n"
        "# old: os.getenv('OLD_SECRET_KEY')\n"
        "DECOY_STR = 'OLD_SECRET_KEY'\n"
        "# old: @click.option('--legacy-mode')\n"
        "DECOY_FLAG = '--legacy-mode'\n"
        "@click.command()\n"
        "@click.option('--strict-mode', is_flag=True)\n"
        "def main():\n"
        "    os.getenv('ACTIVE_SECRET_KEY')\n",
        encoding="utf-8",
    )
    (tmp_path / "index.js").write_text(
        '// npm run test\nconst hint = "npm run test";\n', encoding="utf-8"
    )
    (tmp_path / "README.md").write_text(
        "```bash\ntool --legacy-mode\nnpm run test\n```\n"
        "Set `OLD_SECRET_KEY` environment variable.\n",
        encoding="utf-8",
    )
    res = _check(tmp_path)
    broken = {(f.claim.kind, f.claim.normalized) for f in res.findings}
    assert broken == {
        ("cli_flag", "--legacy-mode"),
        ("cli_command", "npm run test"),
        ("env_var", "OLD_SECRET_KEY"),
    }


def test_treesitter_helpers_git_renames_large_fuzzy_and_warm_cache(tmp_path: Path) -> None:
    # Exercise parse_source, iter_nodes, strip_quotes, parallel >8 files, cache hit,
    # >400 paths _fast_close_path / _fast_close_link, and multi-commit git renames.
    assert strip_quotes("f'hello'") == "hello"
    assert strip_quotes('rf"raw"') == "raw"

    (tmp_path / "pyproject.toml").write_text(
        '[tool.poetry]\nname = "p"\n[tool.poetry.dependencies]\npython = "^3.10"\n'
        '[tool.poetry.scripts]\npcli = "pkg.cli:main"\n',
        encoding="utf-8",
    )
    (tmp_path / "Cargo.toml").write_text(
        '[package]\nname = "c"\nrust-version = "1.75"\n[[bin]]\nname = "cbin"\n',
        encoding="utf-8",
    )
    (tmp_path / "go.mod").write_text("module example.com/m\n\ngo 1.22.0\n", encoding="utf-8")

    src_dir = tmp_path / "pkg"
    src_dir.mkdir()
    for i in range(10):
        (src_dir / f"mod_{i}.py").write_text(
            f"import os\nVAR_{i} = 'ENV_{i}'\nos.getenv(VAR_{i})\n", encoding="utf-8"
        )
    # Create >410 files so _fast_close_path and _fast_close_link >400 branches execute.
    bulk = tmp_path / "many"
    bulk.mkdir()
    for i in range(410):
        (bulk / f"item_{i:03d}.py").write_text("", encoding="utf-8")
    (bulk / "guide_target.md").write_text("# Target Heading\n", encoding="utf-8")

    # Test parse_source + iter_nodes directly
    parsed = parse_source(src_dir / "mod_0.py")
    assert parsed is not None
    tree, _, lang = parsed
    assert lang == "python"
    assert any(n.type == "import_statement" for n in iter_nodes(tree.root_node))
    assert parse_source(tmp_path / "Cargo.toml") is None
    assert (
        extract_python_facts(src_dir / "mod_0.py", "tests/mod_0.py", env_tokens=(b"NO_HIT",))
        == []
    )
    js_dummy = tmp_path / "dummy.js"
    js_dummy.write_text("process.env.FOO;\n", encoding="utf-8")
    assert extract_js_facts(js_dummy, "tests/dummy.js", env_tokens=(b"NO_HIT",)) == []

    # Initialize git repo with 2 commits so git_renames runs
    git_env = {
        "GIT_AUTHOR_DATE": "2024-01-01T00:00:00Z",
        "GIT_COMMITTER_DATE": "2024-01-01T00:00:00Z",
    }
    git_env_later = {
        "GIT_AUTHOR_DATE": "2025-01-01T00:00:00Z",
        "GIT_COMMITTER_DATE": "2025-01-01T00:00:00Z",
    }
    subprocess.run(["git", "init"], cwd=tmp_path, capture_output=True, check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Tester"], cwd=tmp_path, check=True)
    (tmp_path / "AGENTS.md").write_text(
        "Read `many/item_000.py`, `many/item_001.py`, "
        "[G](many/guide_targe.md), `many/item_00x.py`.\n"
        "Run `pcli`.\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "."], cwd=tmp_path, capture_output=True, check=True)
    subprocess.run(
        ["git", "commit", "-m", "init"],
        cwd=tmp_path,
        env=git_env,
        capture_output=True,
        check=True,
    )
    (bulk / "item_000.py").write_text("# updated\n", encoding="utf-8")
    subprocess.run(
        ["git", "mv", "many/item_001.py", "many/item_renamed_001.py"],
        cwd=tmp_path,
        check=True,
    )
    subprocess.run(["git", "add", "."], cwd=tmp_path, capture_output=True, check=True)
    subprocess.run(
        ["git", "commit", "-m", "move and edit"],
        cwd=tmp_path,
        env=git_env_later,
        capture_output=True,
        check=True,
    )

    # Exercise CLI cold + warm run via LinkStore doc_claims & file_facts cache
    cli_args = [
        "check", "-C", str(tmp_path), "--no-baseline", "--format", "json", "--fail-on", "never"
    ]
    for _ in range(2):
        with contextlib.suppress(SystemExit):
            main.main(args=cli_args, standalone_mode=False)
    with LinkStore(tmp_path) as store:
        assert store.load_doc_claims()
        assert store.load_file_facts()


def test_facts_coverage_branches_and_parallel_manifests(tmp_path: Path) -> None:
    (tmp_path / "setup.py").write_text(
        "from setuptools import setup\n"
        'setup(name="s", python_requires=">=3.10", '
        'entry_points={"console_scripts": ["scli = s:main"]})\n',
        encoding="utf-8",
    )
    (tmp_path / "package.json").write_text(
        '{"name": "p", "bin": "./bin/p.js"}\n', encoding="utf-8"
    )
    wf = tmp_path / ".github" / "workflows"
    wf.mkdir(parents=True)
    for i in range(9):
        (wf / f"ci_{i}.yml").write_text("python-version: '3.11'\n", encoding="utf-8")
    (tmp_path / "dyn.py").write_text(
        "import argparse, os\n"
        "p = argparse.ArgumentParser(prog='customcli')\n"
        "sub = p.add_subparsers()\n"
        "dyn_arg = '--dyn'\n"
        "p.add_argument(dyn_arg)\n"
        "sub.add_parser(dyn_arg)\n"
        "os.getenv(dyn_arg)\n"
        "k = 'K_CONST'\n"
        "_ = os.environ[k]\n",
        encoding="utf-8",
    )
    (tmp_path / "dyn.js").write_text(
        "const dynKey = getKey();\n"
        "const v = process.env[dynKey];\n"
        "const { RENAMED: localName, WITH_DEF = '1' } = process.env;\n",
        encoding="utf-8",
    )
    disc = Discovery(tmp_path).discover()
    idx = FactIndex.build(tmp_path, disc.code_files, extra_cli_names=["extracli"])
    assert {"scli", "p", "customcli", "extracli"}.issubset(idx.cli_names)
    assert idx.has_dynamic_cli and idx.has_dynamic_env
    assert {"K_CONST", "RENAMED", "WITH_DEF"}.issubset(idx.env_vars.keys())


def test_stage9_placeholder_env_vars_and_paired_cli_near_misses(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "cliapp"\n[project.scripts]\nmyhttp = "cliapp:main"\n',
        encoding="utf-8",
    )
    (tmp_path / "cliapp.py").write_text(
        "import click, os\n"
        "@click.command()\n"
        "@click.option('--verbose', is_flag=True)\n"
        "def main():\n"
        "    os.getenv('REAL_APP_KEY')\n",
        encoding="utf-8",
    )
    (tmp_path / "package.json").write_text(
        '{"name": "app", "devDependencies": {"@tauri-apps/cli": "^2.0.0"}}\n',
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text(
        "Pass `ENV_VAR` or `VAR_NAME` as your env var name; e.g. `MISSING_APP_KEY`.\n"
        'Say "where `CUSTOM_VAR` is defined in `app.py`".\n'
        "Use `myhttp --bogus-opt`, `bun not-installed-bin`, and "
        "`npm run not-installed-script`.\n",
        encoding="utf-8",
    )
    res = _check(tmp_path)
    broken = {(f.claim.kind, f.claim.normalized) for f in res.findings}
    assert ("env_var", "ENV_VAR") not in broken
    assert ("env_var", "VAR_NAME") not in broken
    assert ("env_var", "CUSTOM_VAR") not in broken
    assert ("env_var", "MISSING_APP_KEY") in broken
    assert ("cli_flag", "--bogus-opt") in broken
    assert ("cli_command", "bun not-installed-bin") not in broken
    assert ("cli_command", "npm run not-installed-script") in broken


def test_product_file_fact_cache_survives_doc_env_var_edit(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text(
        "import os\nos.getenv('ACTIVE_ENV')\nos.getenv('NEW_DOC_ENV')\n",
        encoding="utf-8",
    )
    doc = tmp_path / "README.md"
    doc.write_text("Set `ACTIVE_ENV` environment variable.\n", encoding="utf-8")
    cli_args = [
        "check", "-C", str(tmp_path), "--no-baseline", "--format", "json", "--fail-on", "never"
    ]
    with contextlib.suppress(SystemExit):
        main.main(args=cli_args, standalone_mode=False)
    with LinkStore(tmp_path) as store:
        facts_before = store.load_file_facts()
    assert facts_before["app.py"][3] == "env"

    # Adding a new env var to docs updates env_tokens sig, but product cache still hits
    doc.write_text(
        "Set `ACTIVE_ENV` and `NEW_DOC_ENV` environment variables.\n", encoding="utf-8"
    )
    with contextlib.suppress(SystemExit):
        main.main(args=cli_args, standalone_mode=False)
    with LinkStore(tmp_path) as store:
        facts_after = store.load_file_facts()
    assert facts_after["app.py"][3] == "env"
    assert any(f.name == "NEW_DOC_ENV" for f in facts_after["app.py"][4])

