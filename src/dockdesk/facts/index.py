"""FactIndex: unified, typed repository fact lookup with file:line evidence."""

from __future__ import annotations

import hashlib
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from dockdesk.facts.js_facts import extract_js_facts
from dockdesk.facts.manifests import extract_manifest_facts
from dockdesk.facts.python_facts import extract_python_facts
from dockdesk.facts.treesitter import is_non_product_path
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


def _fast_rel_posix(path: Path, root: Path, root_prefix: str) -> str:
    p_str = str(path)
    if p_str.startswith(root_prefix):
        rel = p_str[len(root_prefix):]
        return rel.replace("\\", "/") if "\\" in rel else rel
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        try:
            return path.resolve().relative_to(root).as_posix()
        except ValueError:
            return path.as_posix()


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
    _myst_labels_cache: Optional[dict[str, str]] = field(default=None)
    _new_cache_entries: list[tuple[str, int, int, str, str, list[Fact]]] = field(
        default_factory=list
    )

    @classmethod
    def build_manifests(
        cls,
        root: Path,
        code_files: list[Path],
        extra_cli_names: Optional[list[str]] = None,
    ) -> FactIndex:
        """Build manifest-only facts fast to seed CLI and package names before doc extraction."""
        idx = cls(root=root.resolve())
        for name in extra_cli_names or []:
            if name.strip():
                idx.cli_names.add(name.strip().lower())

        root_prefix = str(idx.root) + os.sep
        manifest_items: list[tuple[Path, str]] = []
        for path in code_files:
            rel_posix = _fast_rel_posix(path, idx.root, root_prefix)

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

            if _is_manifest(path, rel_posix):
                manifest_items.append((path, rel_posix))

        if len(manifest_items) > 8:
            with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 4)) as pool:
                for file_facts in pool.map(
                    lambda item: extract_manifest_facts(item[0], item[1]), manifest_items
                ):
                    for fact in file_facts:
                        idx.add_fact(fact)
        else:
            for path, rel_posix in manifest_items:
                for fact in extract_manifest_facts(path, rel_posix):
                    idx.add_fact(fact)

        return idx

    @classmethod
    def build(
        cls,
        root: Path,
        code_files: list[Path],
        extra_cli_names: Optional[list[str]] = None,
        *,
        active_kinds: Optional[frozenset[str]] = None,
        env_tokens: Optional[tuple[bytes, ...]] = None,
        skip_git_renames: bool = False,
        cached_facts: Optional[dict[str, tuple[int, int, str, str, list[Fact]]]] = None,
        manifest_index: Optional[FactIndex] = None,
        cached_renames: Optional[dict[str, str]] = None,
    ) -> FactIndex:
        """Build a FactIndex from discovered repository code and manifest files."""
        if manifest_index is not None:
            idx = manifest_index
        else:
            idx = cls.build_manifests(root, code_files, extra_cli_names=extra_cli_names)

        if active_kinds is None:
            base_scope = "full"
            non_prod_scope = "full"
        else:
            base_scope = "+".join(sorted(active_kinds)) if active_kinds else "none"
            if env_tokens is not None and "env" in active_kinds:
                sig = hashlib.sha256(b"|".join(sorted(env_tokens))).hexdigest()[:8]
                non_prod_scope = f"{base_scope}:{sig}"
            else:
                non_prod_scope = base_scope

        cache = cached_facts or {}
        pending: list[tuple[Path, str, int, int, str]] = []
        root_prefix = str(idx.root) + os.sep

        for path in code_files:
            sfx = path.suffix.lower()
            if sfx not in PYTHON_EXTS and sfx not in JS_EXTS:
                continue
            rel_posix = _fast_rel_posix(path, idx.root, root_prefix)
            try:
                st = path.stat()
                mtime_ns = st.st_mtime_ns
                file_size = st.st_size
            except OSError:
                continue

            is_non_prod = is_non_product_path(rel_posix)
            file_scope = non_prod_scope if is_non_prod else base_scope
            cached = cache.get(rel_posix)
            if cached is not None:
                c_mtime, c_size, _c_hash, c_scope, c_facts = cached
                scope_ok = (
                    c_scope == "full"
                    or c_scope == file_scope
                    or (
                        not is_non_prod
                        and base_scope != "full"
                        and c_scope.startswith(base_scope + ":")
                    )
                )
                if c_mtime == mtime_ns and c_size == file_size and scope_ok:
                    for fact in c_facts:
                        idx.add_fact(fact)
                    continue
            pending.append((path, rel_posix, mtime_ns, file_size, file_scope))

        for path, rel_posix, mtime_ns, file_size, file_scope in pending:
            if path.suffix.lower() in PYTHON_EXTS:
                ff = extract_python_facts(
                    path, rel_posix, active_kinds=active_kinds, env_tokens=env_tokens
                )
            else:
                ff = extract_js_facts(
                    path, rel_posix, active_kinds=active_kinds, env_tokens=env_tokens
                )
            ch = ff[0].content_hash if ff else ""
            for fact in ff:
                idx.add_fact(fact)
            idx._new_cache_entries.append((rel_posix, mtime_ns, file_size, ch, file_scope, ff))

        if not skip_git_renames:
            idx.git_renames = (
                cached_renames if cached_renames is not None else _load_git_renames(idx.root)
            )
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
