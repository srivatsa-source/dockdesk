"""Verify `cli_command` claims against package.json, Makefile, justfile, poe, compose, and CLI."""

from __future__ import annotations

import difflib
import re
from typing import Optional

from dockdesk.extract.claims import Claim
from dockdesk.facts.index import FactIndex
from dockdesk.models import EditSuggestion, Fact, Finding

NPM_BUILTINS = frozenset({
    "install", "i", "ci", "test", "t", "start", "stop", "restart",
    "publish", "pack", "init", "exec", "x", "ls", "list", "run", "run-script",
    "version", "audit", "outdated", "update", "upgrade", "up", "uninstall", "remove", "rm",
    "add", "link", "unlink", "config", "cache", "login", "whoami", "help",
    "create", "dlx", "info", "why", "check", "prune", "dedupe", "rebuild",
    "pkg", "store", "patch", "licenses", "env", "setup", "self-update", "eval", "repl", "pm",
    "view", "show", "search", "bugs", "docs", "repo", "dist-tag", "access", "owner", "token",
    "team", "global",
})


def _verify_against_map(
    claim: Claim,
    label: str,
    target: str,
    known_map: dict[str, list[Fact]],
    default_manifest: str,
) -> Finding:
    if target in known_map:
        facts = known_map[target]
        return Finding(
            claim=claim,
            status="VERIFIED",
            severity="info",
            message=f"{label} `{target}` exists",
            evidence=[(f.file, f.line) for f in facts[:3]],
        )

    all_keys = sorted(known_map.keys())
    close = difflib.get_close_matches(target, all_keys, n=1, cutoff=0.65)
    hint = f". did you mean `{close[0]}`?" if close else ""
    suggestion: Optional[EditSuggestion] = None
    if close:
        suggestion = EditSuggestion(
            file=claim.doc_path,
            line_start=claim.line_start,
            line_end=claim.line_end,
            old_text=target,
            new_text=close[0],
            description=f"Replace `{target}` with `{close[0]}`",
        )

    evidence_loc: list[tuple[str, int]] = []
    if all_keys:
        first_fact = known_map[all_keys[0]][0]
        evidence_loc = [(first_fact.file, first_fact.line)]
    else:
        evidence_loc = [(default_manifest, 1)]

    return Finding(
        claim=claim,
        status="BROKEN",
        severity="error",
        message=f"`{claim.normalized}`: no such {label} `{target}`{hint}",
        evidence=evidence_loc,
        suggestion=suggestion,
        condition="unknown_command",
    )


_SKIP_DOC_CONTEXT_RE = re.compile(
    r"(?:^|[^a-z])(?:migration|migrations|migrating|migrate|upgrade|upgrades|upgrading|"
    r"tutorial|tutorials|example|examples)(?:[^a-z]|$)",
    re.I,
)


def _is_migration_tutorial_or_example_doc(claim: Claim) -> bool:
    if _SKIP_DOC_CONTEXT_RE.search(claim.doc_path):
        return True
    heading = str(claim.metadata.get("heading", ""))
    return bool(heading and _SKIP_DOC_CONTEXT_RE.search(heading))


def verify_cli_command(claim: Claim, index: FactIndex) -> Finding:
    """Verify a documented CLI runner or subcommand claim."""
    if _is_migration_tutorial_or_example_doc(claim):
        return Finding(
            claim=claim,
            status="UNVERIFIABLE",
            severity="info",
            message="CLI command in migration/upgrade/tutorial/example documentation",
        )
    parts = claim.normalized.split()
    if len(parts) < 2:
        return Finding(
            claim=claim, status="UNVERIFIABLE", severity="info", message="incomplete command"
        )

    head = parts[0].lower()

    if head in {"npm", "pnpm", "yarn", "bun"}:
        if not index.has_package_json:
            return Finding(
                claim=claim,
                status="UNVERIFIABLE",
                severity="info",
                message="no package.json in repo",
            )
        explicit_run = len(parts) >= 3 and parts[1] == "run"
        script_name = parts[2] if explicit_run else parts[1]
        if not explicit_run and script_name in NPM_BUILTINS:
            return Finding(
                claim=claim, status="VERIFIED", severity="info", message=f"builtin {head} command"
            )
        if not explicit_run and script_name in index.js_bins:
            facts = index.js_bins[script_name]
            return Finding(
                claim=claim,
                status="VERIFIED",
                severity="info",
                message=f"package binary `{script_name}` declared in {facts[0].file}",
                evidence=[(facts[0].file, facts[0].line)],
            )
        if script_name.endswith((".ts", ".mts", ".cts", ".js", ".mjs", ".cjs", ".sh")):
            return Finding(
                claim=claim,
                status="UNVERIFIABLE",
                severity="info",
                message=f"direct script file execution `{script_name}`",
            )
        if (
            not explicit_run
            and script_name not in index.scripts
            and script_name not in index.js_bins
        ):
            return Finding(
                claim=claim,
                status="UNVERIFIABLE",
                severity="info",
                message=(
                    f"`{head} {script_name}` targets a binary not defined in this "
                    "repository's package.json"
                ),
            )
        return _verify_against_map(
            claim, "package.json script", script_name, index.scripts, "package.json"
        )

    if head == "make":
        if not index.has_makefile or index.make_has_wildcard:
            return Finding(
                claim=claim,
                status="UNVERIFIABLE",
                severity="info",
                message="no static Makefile targets",
            )
        return _verify_against_map(
            claim, "Makefile target", parts[1], index.make_targets, "Makefile"
        )

    if head == "just":
        if not index.has_justfile:
            return Finding(
                claim=claim, status="UNVERIFIABLE", severity="info", message="no justfile"
            )
        return _verify_against_map(
            claim, "justfile recipe", parts[1], index.just_targets, "justfile"
        )

    if head == "poe":
        if not index.has_poe:
            return Finding(
                claim=claim, status="UNVERIFIABLE", severity="info", message="no poe tasks"
            )
        return _verify_against_map(
            claim, "poe task", parts[1], index.poe_tasks, "pyproject.toml"
        )

    if len(parts) >= 4 and parts[0] == "docker" and parts[1] == "compose":
        if not index.has_compose:
            return Finding(
                claim=claim, status="UNVERIFIABLE", severity="info", message="no compose file"
            )
        return _verify_against_map(
            claim, "compose service", parts[3], index.compose_services, "docker-compose.yml"
        )

    # Project's own CLI subcommand
    if head in index.cli_names:
        if not index.cli_subcommands:
            return Finding(
                claim=claim,
                status="UNVERIFIABLE",
                severity="info",
                message="no subcommands indexed",
            )
        sub = parts[1].replace("_", "-")
        if sub not in index.cli_subcommands and index.has_dynamic_cli:
            return Finding(
                claim=claim,
                status="UNVERIFIABLE",
                severity="info",
                message=f"{head} uses dynamic/plugin subcommand registration",
            )
        return _verify_against_map(claim, f"{head} subcommand", sub, index.cli_subcommands, ".")

    return Finding(claim=claim, status="UNVERIFIABLE", severity="info", message="unknown runner")
