"""Token-set-first deterministic suggestion matching for env vars and CLI flags."""

from __future__ import annotations

import re
from collections import Counter

_TOKEN_SPLIT_RE = re.compile(r"[^a-z0-9]+")
_CAMEL_SPLIT_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def _tokenize(value: str) -> list[str]:
    cleaned = _CAMEL_SPLIT_RE.sub("_", value.lstrip("-"))
    return [token for token in _TOKEN_SPLIT_RE.split(cleaned.lower()) if token]


def _char_bag(tokens: list[str]) -> Counter[str]:
    return Counter("".join(tokens))


def _bag_overlap(left: Counter[str], right: Counter[str]) -> float:
    union = sum((left | right).values())
    return sum((left & right).values()) / union if union else 0.0


def token_set_matches(name: str, candidates: list[str], cutoff: float = 0.9) -> list[str]:
    """Return candidates that match `name` on token/character multisets first.

    Reordered tokens (`--force-color` vs `--color-force`) and letter-permuted
    identifiers (`CLIFORCE_COLOR` vs `CLICOLOR_FORCE`) are matched before
    edit-distance suggestions are considered.
    """
    query_tokens = _tokenize(name)
    if not query_tokens:
        return []
    query_sorted = sorted(query_tokens)
    query_bag = _char_bag(query_tokens)
    query_lower = name.lower()
    exact: list[str] = []
    fuzzy: list[tuple[float, str]] = []
    for candidate in candidates:
        if candidate.lower() == query_lower:
            continue
        candidate_tokens = _tokenize(candidate)
        if not candidate_tokens:
            continue
        if sorted(candidate_tokens) == query_sorted:
            exact.append(candidate)
            continue
        ratio = _bag_overlap(query_bag, _char_bag(candidate_tokens))
        if ratio >= cutoff:
            fuzzy.append((ratio, candidate))
    if exact:
        return sorted(exact)
    fuzzy.sort(key=lambda item: (-item[0], item[1]))
    return [candidate for _, candidate in fuzzy]
