"""Verify `env_var` claims against environment variable reads in code."""

from __future__ import annotations

import difflib
from typing import Optional

from dockdesk.extract.claims import Claim
from dockdesk.facts.index import FactIndex
from dockdesk.models import EditSuggestion, Finding


def verify_env_var(claim: Claim, index: FactIndex, env_ignore: set[str]) -> Finding:
    """Verify a documented env var against code reads (`os.getenv`, `process.env`, etc.)."""
    name = claim.normalized
    if name in env_ignore:
        return Finding(
            claim=claim, status="UNVERIFIABLE", severity="info", message="ignored env var"
        )

    if name in index.env_vars:
        facts = index.env_vars[name]
        return Finding(
            claim=claim,
            status="VERIFIED",
            severity="info",
            message=f"{name} is read in code",
            evidence=[(f.file, f.line) for f in facts[:3]],
        )

    if not index.env_vars:
        return Finding(
            claim=claim,
            status="UNVERIFIABLE",
            severity="info",
            message="no env var reads indexed in repository",
        )

    all_env = sorted(index.env_vars.keys())
    close = difflib.get_close_matches(name, all_env, n=1, cutoff=0.6)
    if not close:
        # Also match suffix/prefix containment like API_KEY -> OPENAI_API_KEY
        suffix_matches = [k for k in all_env if k.endswith(f"_{name}") or name.endswith(f"_{k}")]
        if suffix_matches:
            close = [suffix_matches[0]]

    ctx = claim.metadata.get("context", "")
    has_env_ctx = bool(claim.metadata.get("has_env_context"))

    # For bare inline UPPER_SNAKE tokens outside explicit env context, only flag
    # if there is a close match to an actual env var read in the repo.
    if ctx == "inline" and not has_env_ctx and not close:
        return Finding(
            claim=claim,
            status="UNVERIFIABLE",
            severity="info",
            message="inline uppercase identifier without explicit env context",
        )

    suggestion: Optional[EditSuggestion] = None
    if close:
        best = close[0]
        best_fact = index.env_vars[best][0]
        evidence = [(best_fact.file, best_fact.line)]
        hint = f" (code reads {best} at {best_fact.file}:{best_fact.line}). did you mean {best}?"
        suggestion = EditSuggestion(
            file=claim.doc_path,
            line_start=claim.line_start,
            line_end=claim.line_end,
            old_text=name,
            new_text=best,
            description=f"Replace `{name}` with `{best}`",
        )
    else:
        first = index.env_vars[all_env[0]][0]
        evidence = [(first.file, first.line)]
        hint = f" (env vars read in code e.g. at {first.file}:{first.line})"

    return Finding(
        claim=claim,
        status="BROKEN",
        severity="error",
        message=f"env var {name} is not read in code{hint}",
        evidence=evidence,
        suggestion=suggestion,
    )
