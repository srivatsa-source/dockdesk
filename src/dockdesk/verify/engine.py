"""Verification engine: runs deterministic rules over extracted claims."""

from __future__ import annotations

import fnmatch
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import pathspec

from dockdesk.config import DockDeskConfig
from dockdesk.discovery import ALWAYS_SKIP_DIRS, load_gitignore_spec
from dockdesk.extract.claims import Claim, ClaimKind
from dockdesk.facts.index import FactIndex
from dockdesk.models import Finding
from dockdesk.verify.rules.agent_file import (
    find_agent_staleness_warnings,
    verify_agent_lockfile,
)
from dockdesk.verify.rules.cli_command import verify_cli_command
from dockdesk.verify.rules.cli_flag import verify_cli_flag
from dockdesk.verify.rules.config_key import verify_config_key
from dockdesk.verify.rules.env_var import verify_env_var
from dockdesk.verify.rules.file_path import verify_file_path
from dockdesk.verify.rules.link import verify_link
from dockdesk.verify.rules.strict import find_undocumented_facts
from dockdesk.verify.rules.version import verify_version
from dockdesk.verify.tiers import apply_tier


@dataclass(frozen=True)
class VerifyResult:
    """Complete result of verifying all claims in a repository."""

    findings: list[Finding]
    all_outcomes: list[Finding]
    total_claims: int
    verified_count: int
    broken_count: int
    unverifiable_count: int


def _collect_repo_paths(
    root: Path, respect_gitignore: bool = True
) -> tuple[dict[str, list[str]], list[str]]:
    """Build basename -> [rel_paths] and sorted rel_paths list for fuzzy suggestions."""
    basenames: dict[str, list[str]] = {}
    all_paths: list[str] = []
    gitignore = load_gitignore_spec(root) if respect_gitignore else None
    root_str = str(root)

    for dirpath, dirnames, filenames in os.walk(root_str):
        rel_dir = os.path.relpath(dirpath, root_str)
        rel_dir_posix = "" if rel_dir == "." else rel_dir.replace(os.sep, "/")

        kept: list[str] = []
        for d in dirnames:
            if d in ALWAYS_SKIP_DIRS:
                continue
            rel_sub = f"{rel_dir_posix}/{d}" if rel_dir_posix else d
            if gitignore and gitignore.match_file(rel_sub + "/"):
                continue
            kept.append(d)
        dirnames[:] = kept

        for fname in filenames:
            rel_posix = f"{rel_dir_posix}/{fname}" if rel_dir_posix else fname
            if gitignore and gitignore.match_file(rel_posix):
                continue
            all_paths.append(rel_posix)
            basenames.setdefault(fname, []).append(rel_posix)

    all_paths.sort()
    return basenames, all_paths


def verify_claims(
    claims: list[Claim],
    index: FactIndex,
    config: Optional[DockDeskConfig] = None,
    strict: Optional[bool] = None,
    precomputed_paths: Optional[tuple[str, ...] | list[str]] = None,
) -> VerifyResult:
    """Run all deterministic rules against extracted claims and return sorted findings."""
    cfg = config or DockDeskConfig()
    use_strict = cfg.strict if strict is None else strict
    ignored_rules = set(cfg.ignore_rules)
    env_ignore = set(cfg.env_ignore)

    gitignore = load_gitignore_spec(index.root) if cfg.respect_gitignore else None
    local_gitignore_cache: dict[Path, Optional[pathspec.GitIgnoreSpec]] = {}
    if precomputed_paths is not None:
        all_rel_paths = list(precomputed_paths)
        repo_basenames: dict[str, list[str]] = {}
        for rel_posix in all_rel_paths:
            fname = rel_posix.rsplit("/", 1)[-1]
            repo_basenames.setdefault(fname, []).append(rel_posix)
    else:
        repo_basenames, all_rel_paths = _collect_repo_paths(index.root, cfg.respect_gitignore)

    all_rel_set = set(all_rel_paths)
    seen_dirs: set[str] = set()
    dir_tail_map: dict[str, list[str]] = {}
    for rel_posix in all_rel_paths:
        pos = rel_posix.find("/")
        while pos != -1:
            d = rel_posix[:pos]
            if d not in seen_dirs:
                seen_dirs.add(d)
                last_seg = d.rsplit("/", 1)[-1]
                dir_tail_map.setdefault(last_seg, []).append(d)
            pos = rel_posix.find("/", pos + 1)

    block_keys_by_span: dict[tuple[str, int, int], set[str]] = {}
    for c in claims:
        if c.kind == ClaimKind.CONFIG_KEY.value:
            span = (c.doc_path, c.line_start, c.line_end)
            s = block_keys_by_span.setdefault(span, set())
            s.add(c.normalized)
            if "." in c.normalized:
                s.add(c.normalized.split(".")[-1])

    explicit_config_files = set(cfg.config_files) | {"dockdesk.toml", "config.yml", "config.yaml"}

    all_outcomes: list[Finding] = []
    seen_broken: set[tuple[str, str]] = set()

    for claim in claims:
        if claim.kind in ignored_rules:
            continue
        if any(fnmatch.fnmatch(claim.normalized, pat) for pat in cfg.ignore_patterns):
            continue

        if claim.kind == ClaimKind.FILE_PATH.value:
            finding = verify_file_path(
                claim,
                index,
                repo_basenames,
                all_rel_paths,
                gitignore,
                local_gitignore_cache,
                all_rel_set,
                dir_tail_map,
            )
        elif claim.kind == ClaimKind.LINK.value:
            finding = verify_link(
                claim,
                index,
                all_rel_paths,
                all_rel_set=all_rel_set,
                dir_set=seen_dirs,
            )
        elif claim.kind == ClaimKind.CLI_COMMAND.value:
            lock_err = verify_agent_lockfile(claim, index)
            finding = lock_err if lock_err is not None else verify_cli_command(claim, index)
        elif claim.kind == ClaimKind.CLI_FLAG.value:
            finding = verify_cli_flag(claim, index)
        elif claim.kind == ClaimKind.ENV_VAR.value:
            finding = verify_env_var(claim, index, env_ignore)
        elif claim.kind == ClaimKind.VERSION.value:
            finding = verify_version(claim, index)
        elif claim.kind == ClaimKind.CONFIG_KEY.value:
            finding = verify_config_key(claim, index, block_keys_by_span, explicit_config_files)
        else:
            continue

        all_outcomes.append(finding)

    all_outcomes.extend(find_agent_staleness_warnings(all_outcomes, index))

    if use_strict:
        all_outcomes.extend(find_undocumented_facts(claims, index, env_ignore))

    # Confidence tiers: measured precision, not rule intent, decides severity.
    all_outcomes = [apply_tier(f) for f in all_outcomes]

    visible: list[Finding] = []
    verified_count = 0
    unverifiable_count = 0

    for f in all_outcomes:
        if f.status == "VERIFIED":
            verified_count += 1
        elif f.status == "UNVERIFIABLE":
            unverifiable_count += 1
        elif f.status == "BROKEN":
            dedup_key = (f.claim.id, f.message)
            if dedup_key not in seen_broken:
                seen_broken.add(dedup_key)
                visible.append(f)

    visible.sort(
        key=lambda f: (
            0 if f.severity == "error" else 1,
            f.claim.doc_path,
            f.claim.line_start,
            f.claim.kind,
            f.claim.normalized,
        )
    )

    return VerifyResult(
        findings=visible,
        all_outcomes=all_outcomes,
        total_claims=len(claims),
        verified_count=verified_count,
        broken_count=len(visible),
        unverifiable_count=unverifiable_count,
    )
