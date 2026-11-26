"""Optional configuration loader for DockDesk (`dockdesk.toml` or `[tool.dockdesk]`)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from dockdesk._compat import tomllib
from dockdesk.models import FailOn


@dataclass
class DockDeskConfig:
    """Configuration for a DockDesk run; defaults work with zero config."""

    include: list[str] = field(default_factory=list)
    exclude: list[str] = field(default_factory=list)
    ignore_rules: list[str] = field(default_factory=list)
    ignore_patterns: list[str] = field(default_factory=list)
    cli_names: list[str] = field(default_factory=list)
    env_ignore: list[str] = field(default_factory=list)
    config_files: list[str] = field(default_factory=list)
    fail_on: FailOn = "error"
    strict: bool = False
    respect_gitignore: bool = True
    baseline_file: str = ".dockdesk-baseline.json"


def _as_str_list(val: Any) -> list[str]:
    if isinstance(val, list):
        return [str(x) for x in val if x is not None]
    return []


def _parse_fail_on(val: Any) -> FailOn:
    s = str(val).lower().strip()
    if s in ("error", "warning", "never"):
        return s  # type: ignore[return-value]
    return "error"


def load_config(root: Path, config_path: Optional[Path] = None) -> DockDeskConfig:
    """Load `dockdesk.toml` or `[tool.dockdesk]` from `pyproject.toml`, else defaults."""
    raw: dict[str, Any] = {}

    if config_path is not None:
        if config_path.is_file():
            raw = tomllib.loads(config_path.read_text(encoding="utf-8"))
    else:
        dockdesk_toml = root / "dockdesk.toml"
        pyproject_toml = root / "pyproject.toml"
        if dockdesk_toml.is_file():
            try:
                raw = tomllib.loads(dockdesk_toml.read_text(encoding="utf-8"))
            except Exception:
                raw = {}
        elif pyproject_toml.is_file():
            try:
                py_data = tomllib.loads(pyproject_toml.read_text(encoding="utf-8"))
                tool = py_data.get("tool", {})
                if isinstance(tool, dict) and isinstance(tool.get("dockdesk"), dict):
                    raw = tool["dockdesk"]
            except Exception:
                raw = {}

    if not raw:
        return DockDeskConfig()

    return DockDeskConfig(
        include=_as_str_list(raw.get("include")),
        exclude=_as_str_list(raw.get("exclude")),
        ignore_rules=_as_str_list(raw.get("ignore_rules")),
        ignore_patterns=_as_str_list(raw.get("ignore_patterns")),
        cli_names=_as_str_list(raw.get("cli_names")),
        env_ignore=_as_str_list(raw.get("env_ignore")),
        config_files=_as_str_list(raw.get("config_files")),
        fail_on=_parse_fail_on(raw.get("fail_on", "error")),
        strict=bool(raw.get("strict", False)),
        respect_gitignore=bool(raw.get("respect_gitignore", True)),
        baseline_file=str(raw.get("baseline_file", ".dockdesk-baseline.json")),
    )
