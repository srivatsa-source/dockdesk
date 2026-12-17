"""Agent instruction file specific rules (lockfile match)."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from dockdesk.extract.claims import Claim
from dockdesk.facts.index import FactIndex
from dockdesk.models import EditSuggestion, Fact, Finding

AGENT_BASENAMES = frozenset({
    "AGENTS.md",
    "CLAUDE.md",
    "GEMINI.md",
    ".cursorrules",
    ".windsurfrules",
})

JS_MANAGERS = frozenset({"npm", "pnpm", "yarn", "bun"})
PY_MANAGERS = frozenset({"uv", "poetry", "pipenv"})


def is_agent_file(doc_path: str) -> bool:
    """Return True if `doc_path` is an AI coding agent instruction file."""
    p = Path(doc_path)
    if p.name in AGENT_BASENAMES:
        return True
    norm = doc_path.replace("\\", "/")
    if norm == ".github/copilot-instructions.md":
        return True
    return norm.startswith(".cursor/rules/") and norm.endswith(".mdc")


def _scoped_lockfile_manager(facts: list[Fact], doc_path: str) -> Optional[tuple[str, Fact]]:
    """Select the unique package manager lockfile in the nearest ancestor directory."""
    if not facts:
        return None
    norm_doc = doc_path.replace("\\", "/")
    doc_dir = Path(norm_doc).parent.as_posix()
    # Root agent files (`.github/...`, `.cursor/...`, `AGENTS.md`) check root-level lockfiles first.
    if doc_dir in {".", ".github", ".cursor"} or doc_dir.startswith(".cursor/"):
        root_facts = [f for f in facts if "/" not in f.file]
        scoped = root_facts if root_facts else facts
    else:
        ancestors: list[str] = []
        cur = Path(doc_dir)
        while True:
            cur_p = cur.as_posix()
            ancestors.append(cur_p)
            if cur_p == ".":
                break
            cur = cur.parent
        scoped = []
        for anc in ancestors:
            if anc == ".":
                matches = [f for f in facts if "/" not in f.file]
            else:
                prefix = anc + "/"
                matches = [
                    f
                    for f in facts
                    if f.file.startswith(prefix) and "/" not in f.file[len(prefix):]
                ]
            if matches:
                scoped = matches
                break
        if not scoped:
            return None

    managers = {f.name for f in scoped}
    if len(managers) != 1:
        return None
    mgr = next(iter(managers))
    return mgr, scoped[0]


def verify_agent_lockfile(claim: Claim, index: FactIndex) -> Optional[Finding]:
    """Verify package manager commands in agent files match the repository's lockfile."""
    if not is_agent_file(claim.doc_path):
        return None
    parts = claim.normalized.split()
    if not parts:
        return None
    head = parts[0].lower()

    # Skip global installs (`npm install -g ...`, `npm create ...`)
    raw_lower = claim.raw_text.lower()
    if (
        " -g " in raw_lower
        or " --global " in raw_lower
        or (len(parts) > 1 and parts[1] == "create")
    ):
        return None

    eco = "js" if head in JS_MANAGERS else ("python" if head in PY_MANAGERS else "")
    if not eco:
        return None

    unique = _scoped_lockfile_manager(index.lockfiles.get(eco, []), claim.doc_path)
    if unique is None:
        return None
    expected_mgr, lock_fact = unique
    if head == expected_mgr:
        return None

    return Finding(
        claim=claim,
        status="BROKEN",
        severity="error",
        message=(
            f"agent file uses `{head}`, but repository lockfile `{lock_fact.file}` "
            f"uses `{expected_mgr}`"
        ),
        evidence=[(lock_fact.file, lock_fact.line)],
        suggestion=EditSuggestion(
            file=claim.doc_path,
            line_start=claim.line_start,
            line_end=claim.line_end,
            old_text=head,
            new_text=expected_mgr,
            description=f"Replace `{head}` with `{expected_mgr}` to match `{lock_fact.file}`",
        ),
        condition="lockfile_mismatch",
    )
