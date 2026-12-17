"""Verify `env_var` claims against environment variable reads in code."""

from __future__ import annotations

import difflib
from typing import Optional

from dockdesk.extract.claims import Claim
from dockdesk.facts.index import FactIndex
from dockdesk.facts.treesitter import is_non_product_path
from dockdesk.models import EditSuggestion, Finding
from dockdesk.verify.similarity import token_set_matches

_COMMON_ENV_SUFFIXES = (
    "_ACCESS_TOKEN",
    "_API_KEY",
    "_AUTH_TOKEN",
    "_BASE_URL",
    "_CLIENT_ID",
    "_CLIENT_SECRET",
    "_ENDPOINT_URL",
    "_PRIVATE_KEY",
    "_PUBLIC_KEY",
    "_REST_TOKEN",
    "_REST_URL",
    "_SECRET_KEY",
    "_SECRET",
    "_TOKEN",
    "_URL",
    "_URI",
    "_KEY",
    "_HOST",
    "_PORT",
    "_PATH",
    "_DIR",
    "_MODE",
    "_MODEL",
    "_BIN",
    "_CONFIG",
    "_TIMEOUT",
)
_FRAMEWORK_ENV_PREFIXES = ("NUXT_", "NEXT_PUBLIC_", "VITE_", "EXPO_PUBLIC_", "REACT_APP_")


def _close_env_match(name: str, all_env: list[str], index: FactIndex) -> list[str]:
    cutoff = 0.84 if index.has_dynamic_env else 0.78
    close = token_set_matches(name, all_env)[:1]
    if not close:
        close = difflib.get_close_matches(name, all_env, n=1, cutoff=cutoff)
    if close:
        best = close[0]
        if any(name == f"{pfx}{best}" for pfx in _FRAMEWORK_ENV_PREFIXES):
            close = []
        # Reject cross-provider / cross-feature matches sharing only a prefix or generic suffix.
        if close:
            parts_a = name.split("_")
            parts_b = best.split("_")
            common_pref = 0
            for a_tok, b_tok in zip(parts_a, parts_b):
                if a_tok == b_tok:
                    common_pref += 1
                else:
                    break
            if common_pref >= 1 and (len(parts_a) > common_pref or len(parts_b) > common_pref):
                if len(parts_a) != len(parts_b):
                    close = []
                else:
                    tail_a = "_".join(parts_a[common_pref:])
                    tail_b = "_".join(parts_b[common_pref:])
                    if difflib.SequenceMatcher(None, tail_a, tail_b).ratio() < 0.78:
                        close = []
        if close:
            for suf in _COMMON_ENV_SUFFIXES:
                if name.endswith(suf) and best.endswith(suf):
                    stem_a = name[: -len(suf)]
                    stem_b = best[: -len(suf)]
                    if stem_a and stem_b:
                        ratio = difflib.SequenceMatcher(None, stem_a, stem_b).ratio()
                        if ratio < 0.74:
                            close = []
                    break
        if (
            close
            and index.has_dynamic_env
            and all(is_non_product_path(f.file) for f in index.env_vars[close[0]])
        ):
            close = []
    if not close:
        # Match missing service prefix (e.g. API_KEY -> OPENAI_API_KEY), only against product code
        suffix_matches = [
            k
            for k in all_env
            if k.endswith(f"_{name}")
            and not any(k.startswith(pfx) for pfx in ("PYTEST_", "TEST_"))
            and any(not is_non_product_path(f.file) for f in index.env_vars[k])
        ]
        if suffix_matches:
            close = [suffix_matches[0]]
    return close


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
    close = _close_env_match(name, all_env, index)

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

    # When code reads env vars dynamically (e.g. helper functions or BaseSettings) and
    # no close-match typo was found, absence from static literals is inconclusive.
    if index.has_dynamic_env and not close:
        return Finding(
            claim=claim,
            status="UNVERIFIABLE",
            severity="info",
            message="repository uses dynamic env var lookups",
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
        condition="unknown_env_var",
    )
