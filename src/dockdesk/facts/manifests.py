"""Fact extractor for project manifests (package.json, pyproject, Makefile, CI, etc.)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from dockdesk._compat import tomllib
from dockdesk.facts.treesitter import sha256_bytes
from dockdesk.models import Fact


def _find_line(lines: list[str], needle: str, default: int = 1) -> int:
    for idx, line in enumerate(lines, start=1):
        if needle in line:
            return idx
    return default


LOCKFILE_MANAGERS: dict[str, tuple[str, str]] = {
    "pnpm-lock.yaml": ("js", "pnpm"),
    "yarn.lock": ("js", "yarn"),
    "package-lock.json": ("js", "npm"),
    "bun.lockb": ("js", "bun"),
    "bun.lock": ("js", "bun"),
    "uv.lock": ("python", "uv"),
    "poetry.lock": ("python", "poetry"),
    "Pipfile.lock": ("python", "pipenv"),
}


def extract_manifest_facts(path: Path, rel_path: str) -> list[Fact]:
    """Extract facts from a manifest, taskfile, lockfile, or workflow file."""
    if path.name in LOCKFILE_MANAGERS:
        eco, mgr = LOCKFILE_MANAGERS[path.name]
        return [Fact("lockfile", mgr, eco, rel_path, 1, "lockfile")]

    try:
        raw_bytes = path.read_bytes()
    except OSError:
        return []

    chash = sha256_bytes(raw_bytes)
    text = raw_bytes.decode("utf-8", errors="replace")
    lines = text.splitlines()
    name = path.name
    lower_name = name.lower()
    facts: list[Fact] = []

    if name == "package.json":
        _extract_package_json(text, lines, rel_path, chash, facts)
    elif name == "pyproject.toml":
        _extract_pyproject(text, lines, rel_path, chash, facts)
    elif name == "setup.py":
        _extract_setup_py(lines, rel_path, chash, facts)
    elif name == "setup.cfg":
        _extract_setup_cfg(lines, rel_path, chash, facts)
    elif name == "Cargo.toml":
        _extract_cargo_toml(text, lines, rel_path, chash, facts)
    elif name == "go.mod":
        _extract_go_mod(lines, rel_path, chash, facts)
    elif lower_name in ("makefile", "gnumakefile"):
        _extract_makefile(lines, rel_path, chash, facts)
    elif lower_name == "justfile":
        _extract_justfile(lines, rel_path, chash, facts)
    elif lower_name in ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"):
        _extract_compose(lines, rel_path, chash, facts)
    elif name in (".nvmrc", ".node-version"):
        ver = text.strip().lstrip("v")
        if ver and ver[0].isdigit():
            facts.append(Fact("version", "node", ver, rel_path, 1, chash))
    elif name == ".python-version":
        ver = text.strip()
        if ver and ver[0].isdigit():
            facts.append(Fact("version", "python", ver, rel_path, 1, chash))
    elif rel_path.startswith(".github/workflows/") and lower_name.endswith((".yml", ".yaml")):
        _extract_workflow_versions(lines, rel_path, chash, facts)
    elif lower_name.endswith(".schema.json") or lower_name == "schema.json":
        _extract_json_schema(text, lines, rel_path, chash, facts)

    return facts


def _extract_package_json(
    text: str, lines: list[str], rel_path: str, chash: str, facts: list[Fact]
) -> None:
    try:
        data: Any = json.loads(text)
    except json.JSONDecodeError:
        return
    if not isinstance(data, dict):
        return

    if isinstance(data.get("name"), str) and data["name"].strip():
        pkg_name = str(data["name"]).strip()
        facts.append(Fact("package_name", pkg_name, pkg_name, rel_path, 1, chash))

    scripts = data.get("scripts")
    if isinstance(scripts, dict):
        for sname, scmd in scripts.items():
            ln = _find_line(lines, f'"{sname}"')
            facts.append(Fact("script", str(sname), str(scmd), rel_path, ln, chash))

    bin_field = data.get("bin")
    if isinstance(bin_field, dict):
        for bname, target in bin_field.items():
            ln = _find_line(lines, f'"{bname}"')
            facts.append(Fact("cli_name", str(bname), str(target), rel_path, ln, chash))
    elif isinstance(bin_field, str) and isinstance(data.get("name"), str):
        pkg_name = str(data["name"]).split("/")[-1]
        ln = _find_line(lines, '"bin"')
        facts.append(Fact("cli_name", pkg_name, bin_field, rel_path, ln, chash))

    engines = data.get("engines")
    if isinstance(engines, dict) and "node" in engines:
        ln = _find_line(lines, '"node"')
        facts.append(Fact("version", "node", str(engines["node"]), rel_path, ln, chash))

    for dep_section in ("dependencies", "devDependencies"):
        deps = data.get(dep_section)
        if isinstance(deps, dict):
            for pkg in deps:
                pkg_s = str(pkg).strip()
                if not pkg_s:
                    continue
                base = pkg_s.split("/")[-1]
                facts.append(Fact("script_bin", base, pkg_s, rel_path, 1, chash))
                if base != pkg_s:
                    facts.append(Fact("script_bin", pkg_s, pkg_s, rel_path, 1, chash))
                    if pkg_s.startswith("@") and base == "cli":
                        scope = pkg_s.split("/", 1)[0].lstrip("@")
                        if scope:
                            facts.append(Fact("script_bin", scope, pkg_s, rel_path, 1, chash))
                            if scope.endswith("-apps"):
                                facts.append(
                                    Fact("script_bin", scope[:-5], pkg_s, rel_path, 1, chash)
                                )


def _extract_pyproject(
    text: str, lines: list[str], rel_path: str, chash: str, facts: list[Fact]
) -> None:
    try:
        data = tomllib.loads(text)
    except Exception:
        return

    project = data.get("project", {})
    if isinstance(project, dict):
        req_py = project.get("requires-python")
        if isinstance(req_py, str):
            ln = _find_line(lines, "requires-python")
            facts.append(Fact("version", "python", req_py, rel_path, ln, chash))
        scripts = project.get("scripts")
        if isinstance(scripts, dict):
            for sname, target in scripts.items():
                ln = _find_line(lines, str(sname))
                facts.append(Fact("cli_name", str(sname), str(target), rel_path, ln, chash))

    tool = data.get("tool", {})
    if isinstance(tool, dict):
        poetry = tool.get("poetry", {})
        if isinstance(poetry, dict):
            deps = poetry.get("dependencies", {})
            if isinstance(deps, dict) and isinstance(deps.get("python"), str):
                ln = _find_line(lines, "python")
                facts.append(Fact("version", "python", deps["python"], rel_path, ln, chash))
            pscripts = poetry.get("scripts")
            if isinstance(pscripts, dict):
                for sname, target in pscripts.items():
                    ln = _find_line(lines, str(sname))
                    facts.append(Fact("cli_name", str(sname), str(target), rel_path, ln, chash))

        poe = tool.get("poe", {})
        if isinstance(poe, dict):
            tasks = poe.get("tasks", {})
            if isinstance(tasks, dict):
                for tname, tval in tasks.items():
                    ln = _find_line(lines, str(tname))
                    facts.append(Fact("poe_task", str(tname), str(tval), rel_path, ln, chash))


def _extract_setup_py(lines: list[str], rel_path: str, chash: str, facts: list[Fact]) -> None:
    for idx, line in enumerate(lines, start=1):
        m = re.search(r"""python_requires\s*=\s*["']([^"']+)["']""", line)
        if m:
            facts.append(Fact("version", "python", m.group(1), rel_path, idx, chash))
        entry_pat = r"""["']([A-Za-z0-9_.-]+)\s*=\s*[A-Za-z0-9_.]+:[A-Za-z0-9_]+["']"""
        for cm in re.finditer(entry_pat, line):
            facts.append(Fact("cli_name", cm.group(1), line.strip(), rel_path, idx, chash))


def _extract_setup_cfg(lines: list[str], rel_path: str, chash: str, facts: list[Fact]) -> None:
    in_entry_points = False
    in_console_scripts = False
    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            in_entry_points = stripped.lower() == "[options.entry_points]"
            in_console_scripts = False
            continue
        m = re.match(r"^\s*python_requires\s*=\s*(.+)$", line)
        if m:
            facts.append(Fact("version", "python", m.group(1).strip(), rel_path, idx, chash))
            continue
        if in_entry_points:
            if re.match(r"^console_scripts\s*=", stripped):
                in_console_scripts = True
                continue
            if stripped and not line.startswith((" ", "\t")) and "=" in stripped:
                in_console_scripts = False
            elif in_console_scripts and "=" in stripped and not stripped.startswith("#"):
                cmd = stripped.split("=", 1)[0].strip()
                if cmd:
                    facts.append(Fact("cli_name", cmd, stripped, rel_path, idx, chash))


def _extract_cargo_toml(
    text: str, lines: list[str], rel_path: str, chash: str, facts: list[Fact]
) -> None:
    try:
        data = tomllib.loads(text)
    except Exception:
        return
    pkg = data.get("package", {})
    if isinstance(pkg, dict):
        rv = pkg.get("rust-version")
        if isinstance(rv, str):
            ln = _find_line(lines, "rust-version")
            facts.append(Fact("version", "rust", rv, rel_path, ln, chash))
    bins = data.get("bin", [])
    if isinstance(bins, list):
        for b in bins:
            if isinstance(b, dict) and isinstance(b.get("name"), str):
                ln = _find_line(lines, b["name"])
                facts.append(Fact("cli_name", b["name"], rel_path, rel_path, ln, chash))


def _extract_go_mod(lines: list[str], rel_path: str, chash: str, facts: list[Fact]) -> None:
    for idx, line in enumerate(lines, start=1):
        m = re.match(r"^\s*go\s+(\d+\.\d+(?:\.\d+)?)\s*$", line)
        if m:
            facts.append(Fact("version", "go", m.group(1), rel_path, idx, chash))


def _extract_makefile(lines: list[str], rel_path: str, chash: str, facts: list[Fact]) -> None:
    has_wildcard = False
    for idx, line in enumerate(lines, start=1):
        if line.startswith(("\t", " ", "#")):
            continue
        m = re.match(r"^([A-Za-z0-9_./%-]+)\s*:(?!=)", line)
        if not m:
            continue
        target = m.group(1)
        if "%" in target:
            has_wildcard = True
            continue
        if target.startswith("."):
            continue
        facts.append(Fact("make_target", target, target, rel_path, idx, chash))
    if has_wildcard:
        facts.append(Fact("make_wildcard", "*", "*", rel_path, 1, chash))


def _extract_justfile(lines: list[str], rel_path: str, chash: str, facts: list[Fact]) -> None:
    for idx, line in enumerate(lines, start=1):
        if line.startswith((" ", "\t", "#", "@set", "set ", "alias ", "export ")):
            continue
        m = re.match(r"^@?([A-Za-z0-9_-]+)(?:\s+[^:]*)?\s*:", line)
        if m:
            target = m.group(1)
            facts.append(Fact("just_target", target, target, rel_path, idx, chash))


def _extract_compose(lines: list[str], rel_path: str, chash: str, facts: list[Fact]) -> None:
    in_services = False
    services_indent = -1
    service_item_indent: int | None = None

    for idx, raw in enumerate(lines, start=1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        if re.match(r"^services\s*:\s*$", stripped):
            in_services = True
            services_indent = indent
            service_item_indent = None
            continue
        if in_services:
            if indent <= services_indent:
                in_services = False
                continue
            if service_item_indent is None:
                service_item_indent = indent
            if indent == service_item_indent:
                m = re.match(r"^([A-Za-z0-9_.-]+)\s*:", stripped)
                if m:
                    svc = m.group(1)
                    facts.append(Fact("compose_service", svc, svc, rel_path, idx, chash))


def _extract_workflow_versions(
    lines: list[str], rel_path: str, chash: str, facts: list[Fact]
) -> None:
    for idx, line in enumerate(lines, start=1):
        for key, runtime in (
            ("python-version", "python"),
            ("node-version", "node"),
            ("go-version", "go"),
        ):
            m = re.search(rf"{key}\s*:\s*(.+)$", line)
            if not m:
                continue
            val = m.group(1).strip()
            if "${{" in val:
                continue
            # Handle inline arrays like ["3.9", "3.10", "3.11"] or single scalar "3.11"
            versions = re.findall(r"(\d+(?:\.\d+)*)", val)
            for v in versions:
                facts.append(Fact("ci_version", runtime, v, rel_path, idx, chash))


def _extract_json_schema(
    text: str, lines: list[str], rel_path: str, chash: str, facts: list[Fact]
) -> None:
    try:
        data: Any = json.loads(text)
    except json.JSONDecodeError:
        return
    if not isinstance(data, dict):
        return

    def _walk_props(obj: dict[str, Any], prefix: str = "") -> None:
        props = obj.get("properties")
        if not isinstance(props, dict):
            return
        for k, sub in props.items():
            full = f"{prefix}.{k}" if prefix else str(k)
            ln = _find_line(lines, f'"{k}"')
            facts.append(Fact("config_key", full, "schema", rel_path, ln, chash))
            if isinstance(sub, dict):
                _walk_props(sub, full)

    _walk_props(data)
