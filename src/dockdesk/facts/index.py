"""FactIndex: unified, typed repository fact lookup with file:line evidence."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from dockdesk.facts.js_facts import extract_js_facts
from dockdesk.facts.manifests import extract_manifest_facts
from dockdesk.facts.python_facts import extract_python_facts
from dockdesk.models import Fact

PYTHON_EXTS = frozenset({".py", ".pyi"})
JS_EXTS = frozenset({".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"})
MANIFEST_NAMES = frozenset({
    "package.json", "pyproject.toml", "setup.py", "setup.cfg",
    "Cargo.toml", "go.mod", "Makefile", "makefile", "GNUmakefile",
    "justfile", "Justfile", "docker-compose.yml", "docker-compose.yaml",
    "compose.yml", "compose.yaml", ".nvmrc", ".node-version", ".python-version",
    "schema.json", "pnpm-lock.yaml", "package-lock.json", "yarn.lock",
    "bun.lockb", "bun.lock", "uv.lock", "poetry.lock", "Pipfile.lock",
})


def _is_manifest(path: Path, rel_posix: str) -> bool:
    if path.name in MANIFEST_NAMES or path.name.lower().endswith(".schema.json"):
        return True
    return rel_posix.startswith(".github/workflows/") and path.suffix.lower() in (".yml", ".yaml")


def _load_git_renames(root: Path) -> dict[str, str]:
    """Read recent git rename history (`old_path -> new_path`) for better file suggestions."""
    if not (root / ".git").exists():
        return {}
    try:
        proc = subprocess.run(
            ["git", "log", "--diff-filter=R", "--summary", "--format=", "-n", "100"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    if proc.returncode != 0:
        return {}

    renames: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line.startswith("rename "):
            continue
        body = line[7:].rsplit(" (", 1)[0].strip()
        if " => " not in body:
            continue
        if "{" in body and "}" in body:
            prefix, rest = body.split("{", 1)
            middle, suffix = rest.split("}", 1)
            old_mid, new_mid = middle.split(" => ", 1)
            old_p = (prefix + old_mid + suffix).replace("//", "/")
            new_p = (prefix + new_mid + suffix).replace("//", "/")
        else:
            old_p, new_p = body.split(" => ", 1)
        old_p = old_p.strip()
        new_p = new_p.strip()
        if (root / new_p).exists() and old_p not in renames:
            renames[old_p] = new_p
    return renames


@dataclass
class FactIndex:
    """In-memory typed index of code & manifest facts for a repository."""

    root: Path
    facts: list[Fact] = field(default_factory=list)
    env_vars: dict[str, list[Fact]] = field(default_factory=dict)
    cli_flags: dict[str, list[Fact]] = field(default_factory=dict)
    cli_subcommands: dict[str, list[Fact]] = field(default_factory=dict)
    cli_names: set[str] = field(default_factory=set)
    package_names: set[str] = field(default_factory=set)
    cli_allow_unknown: bool = False
    has_dynamic_cli: bool = False
    has_dynamic_env: bool = False
    scripts: dict[str, list[Fact]] = field(default_factory=dict)
    js_bins: dict[str, list[Fact]] = field(default_factory=dict)
    has_package_json: bool = False
    make_targets: dict[str, list[Fact]] = field(default_factory=dict)
    has_makefile: bool = False
    make_has_wildcard: bool = False
    just_targets: dict[str, list[Fact]] = field(default_factory=dict)
    has_justfile: bool = False
    poe_tasks: dict[str, list[Fact]] = field(default_factory=dict)
    has_poe: bool = False
    compose_services: dict[str, list[Fact]] = field(default_factory=dict)
    has_compose: bool = False
    versions: dict[str, list[Fact]] = field(default_factory=dict)
    ci_versions: dict[str, list[Fact]] = field(default_factory=dict)
    config_keys: dict[str, list[Fact]] = field(default_factory=dict)
    lockfiles: dict[str, list[Fact]] = field(default_factory=dict)
    git_renames: dict[str, str] = field(default_factory=dict)
    _markdown_headings_cache: dict[str, set[str]] = field(default_factory=dict)

    @classmethod
    def build(
        cls,
        root: Path,
        code_files: list[Path],
        extra_cli_names: Optional[list[str]] = None,
    ) -> FactIndex:
        """Build a FactIndex from discovered repository code and manifest files."""
        idx = cls(root=root.resolve())
        for name in extra_cli_names or []:
            if name.strip():
                idx.cli_names.add(name.strip().lower())

        for path in code_files:
            try:
                rel_posix = path.resolve().relative_to(idx.root).as_posix()
            except ValueError:
                rel_posix = path.as_posix()

            lower_name = path.name.lower()
            if path.name == "package.json":
                idx.has_package_json = True
            elif lower_name in ("makefile", "gnumakefile"):
                idx.has_makefile = True
            elif lower_name == "justfile":
                idx.has_justfile = True
            elif lower_name in (
                "docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"
            ):
                idx.has_compose = True

            file_facts: list[Fact] = []
            if _is_manifest(path, rel_posix):
                file_facts.extend(extract_manifest_facts(path, rel_posix))
            if path.suffix.lower() in PYTHON_EXTS:
                file_facts.extend(extract_python_facts(path, rel_posix))
            elif path.suffix.lower() in JS_EXTS:
                file_facts.extend(extract_js_facts(path, rel_posix))

            for fact in file_facts:
                idx.add_fact(fact)

        idx.git_renames = _load_git_renames(idx.root)
        return idx

    def add_fact(self, fact: Fact) -> None:
        """Index a single Fact into typed lookup tables."""
        self.facts.append(fact)
        if fact.kind == "env_var":
            self.env_vars.setdefault(fact.name, []).append(fact)
        elif fact.kind == "cli_flag":
            self.cli_flags.setdefault(fact.name, []).append(fact)
        elif fact.kind == "cli_subcommand":
            self.cli_subcommands.setdefault(fact.name, []).append(fact)
        elif fact.kind == "cli_name":
            if not any(
                seg in {"examples", "example", "samples", "fixtures", "test", "tests"}
                for seg in Path(fact.file).parts[:-1]
            ):
                self.cli_names.add(fact.name.lower())
        elif fact.kind == "package_name":
            self.package_names.add(fact.name)
            if "/" in fact.name:
                self.package_names.add(fact.name.split("/")[-1])
        elif fact.kind == "cli_allow_unknown":
            self.cli_allow_unknown = True
        elif fact.kind == "dynamic_cli":
            self.has_dynamic_cli = True
        elif fact.kind == "dynamic_env":
            self.has_dynamic_env = True
        elif fact.kind == "script":
            self.scripts.setdefault(fact.name, []).append(fact)
        elif fact.kind == "script_bin":
            self.js_bins.setdefault(fact.name, []).append(fact)
        elif fact.kind == "make_target":
            self.make_targets.setdefault(fact.name, []).append(fact)
        elif fact.kind == "make_wildcard":
            self.make_has_wildcard = True
        elif fact.kind == "just_target":
            self.just_targets.setdefault(fact.name, []).append(fact)
        elif fact.kind == "poe_task":
            self.has_poe = True
            self.poe_tasks.setdefault(fact.name, []).append(fact)
        elif fact.kind == "compose_service":
            self.compose_services.setdefault(fact.name, []).append(fact)
        elif fact.kind == "version":
            self.versions.setdefault(fact.name, []).append(fact)
        elif fact.kind == "ci_version":
            self.ci_versions.setdefault(fact.name, []).append(fact)
        elif fact.kind == "config_key":
            self.config_keys.setdefault(fact.name, []).append(fact)
            if "." in fact.name:
                self.config_keys.setdefault(fact.name.split(".")[-1], []).append(fact)
        elif fact.kind == "lockfile":
            self.lockfiles.setdefault(fact.value, []).append(fact)
