"""Verify `config_key` claims against schema and config-class facts."""

from __future__ import annotations

import difflib
import re
from typing import Optional

from dockdesk.extract.claims import Claim
from dockdesk.facts.index import FactIndex
from dockdesk.models import EditSuggestion, Finding

THIRD_PARTY_BLOCK_KEYS = frozenset({
    "jobs", "runs-on", "steps", "uses", "on", "permissions",
    "mcpServers", "services", "volumes", "ports",
    "dependencies", "dev-dependencies", "build-system",
    "apiVersion", "kind", "metadata", "spec",
    "openapi", "paths", "components",
    "jsonrpc", "$schema", "$defs", "definitions", "properties", "required",
    "tools", "messages", "role", "content", "theme", "providers",
})


def verify_config_key(
    claim: Claim,
    index: FactIndex,
    block_keys_by_span: dict[tuple[str, int, int], set[str]],
    explicit_config_files: set[str],
) -> Finding:
    """Verify a documented configuration key when the snippet clearly targets project config."""
    if not index.config_keys:
        return Finding(
            claim=claim,
            status="UNVERIFIABLE",
            severity="info",
            message="no project config schema indexed",
        )

    span_key = (claim.doc_path, claim.line_start, claim.line_end)
    sibling_keys = block_keys_by_span.get(span_key, set())
    if sibling_keys & THIRD_PARTY_BLOCK_KEYS:
        return Finding(
            claim=claim,
            status="UNVERIFIABLE",
            severity="info",
            message="block looks like a third-party schema",
        )

    hint = str(claim.metadata.get("hint", "")).lower()
    hint_matches_config = (
        "~/" not in hint
        and "~\\" not in hint
        and any(
            re.search(rf"(?<![a-z0-9_.-]){re.escape(cf.lower())}(?![a-z0-9_.-])", hint)
            for cf in explicit_config_files
        )
    )

    if not hint_matches_config:
        return Finding(
            claim=claim,
            status="UNVERIFIABLE",
            severity="info",
            message="snippet does not reference an explicit project config file",
        )

    key = claim.normalized
    leaf = key.split(".")[-1]
    if key in index.config_keys or leaf in index.config_keys:
        facts = index.config_keys.get(key) or index.config_keys.get(leaf, [])
        return Finding(
            claim=claim,
            status="VERIFIED",
            severity="info",
            message=f"config key `{key}` is defined",
            evidence=[(f.file, f.line) for f in facts[:2]],
        )

    # Do not flag parent section headers whose children are known keys
    if any(k.startswith(f"{key}.") for k in index.config_keys):
        return Finding(
            claim=claim,
            status="VERIFIED",
            severity="info",
            message=f"config section `{key}` has known child keys",
        )

    all_keys = sorted(index.config_keys.keys())
    close = difflib.get_close_matches(leaf, all_keys, n=1, cutoff=0.65)
    suggestion: Optional[EditSuggestion] = None
    hint_txt = ""
    if close:
        best = close[0]
        best_fact = index.config_keys[best][0]
        evidence = [(best_fact.file, best_fact.line)]
        hint_txt = f". did you mean `{best}`?"
        suggestion = EditSuggestion(
            file=claim.doc_path,
            line_start=claim.line_start,
            line_end=claim.line_end,
            old_text=leaf,
            new_text=best,
            description=f"Replace config key `{leaf}` with `{best}`",
        )
    else:
        first = index.config_keys[all_keys[0]][0]
        evidence = [(first.file, first.line)]

    return Finding(
        claim=claim,
        status="BROKEN",
        severity="error",
        message=f"config key `{key}` is never read by project config{hint_txt}",
        evidence=evidence,
        suggestion=suggestion,
        condition="unknown_config_key",
    )
