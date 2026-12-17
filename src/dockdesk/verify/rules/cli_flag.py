"""Verify `cli_flag` claims against tree-sitter extracted CLI definitions."""

from __future__ import annotations

import difflib
from typing import Optional

from dockdesk.extract.claims import Claim
from dockdesk.facts.index import FactIndex
from dockdesk.facts.treesitter import is_non_product_path
from dockdesk.models import EditSuggestion, Finding
from dockdesk.verify.similarity import token_set_matches


def verify_cli_flag(claim: Claim, index: FactIndex) -> Finding:
    """Verify a documented `--flag` against extracted CLI option definitions."""
    if not index.cli_flags or index.cli_allow_unknown:
        return Finding(
            claim=claim,
            status="UNVERIFIABLE",
            severity="info",
            message="no strict CLI flag definitions indexed",
        )

    flag = claim.normalized
    if flag == "--help":
        first = next(iter(index.cli_flags.values()))[0]
        return Finding(
            claim=claim,
            status="VERIFIED",
            severity="info",
            message="builtin --help flag",
            evidence=[(first.file, first.line)],
        )

    if flag in index.cli_flags:
        facts = index.cli_flags[flag]
        return Finding(
            claim=claim,
            status="VERIFIED",
            severity="info",
            message=f"{flag} is defined",
            evidence=[(f.file, f.line) for f in facts[:3]],
        )

    all_flags = sorted(index.cli_flags.keys())
    cutoff = 0.78 if index.has_dynamic_cli else 0.72
    close = token_set_matches(flag, all_flags)[:1]
    if not close:
        close = difflib.get_close_matches(flag, all_flags, n=1, cutoff=cutoff)
    if (index.has_dynamic_cli or is_non_product_path(claim.doc_path)) and not close:
        return Finding(
            claim=claim,
            status="UNVERIFIABLE",
            severity="info",
            message=f"{flag} skipped because CLI uses dynamic/example definitions",
        )
    hint = ""
    suggestion: Optional[EditSuggestion] = None
    if close:
        best = close[0]
        best_fact = index.cli_flags[best][0]
        hint = f" ({best_fact.file}:{best_fact.line} defines {best}). did you mean {best}?"
        evidence = [(best_fact.file, best_fact.line)]
        suggestion = EditSuggestion(
            file=claim.doc_path,
            line_start=claim.line_start,
            line_end=claim.line_end,
            old_text=flag,
            new_text=best,
            description=f"Replace `{flag}` with `{best}`",
        )
    else:
        first = index.cli_flags[all_flags[0]][0]
        evidence = [(first.file, first.line)]
        hint = f" (CLI options defined at {first.file}:{first.line})"

    return Finding(
        claim=claim,
        status="BROKEN",
        severity="error",
        message=f"{flag} not defined{hint}",
        evidence=evidence,
        suggestion=suggestion,
        condition="unknown_flag",
    )
