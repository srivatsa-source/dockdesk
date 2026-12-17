"""Agent instruction file specific rules (lockfile match and git staleness)."""

from __future__ import annotations

import contextlib
import subprocess
from pathlib import Path
from typing import Optional

from dockdesk.extract.claims import Claim, ClaimKind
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
_DOC_EVIDENCE_EXTS = frozenset({".md", ".mdx", ".mdc", ".rst", ".markdown", ".txt", ".adoc"})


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


def _git_blame_line_timestamps(root: Path, rel_doc: str) -> dict[int, tuple[str, int]]:
    """Return {1_based_line: (commit_sha, author_time)} for a tracked file."""
    try:
        proc = subprocess.run(
            ["git", "blame", "--line-porcelain", rel_doc],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=5.0,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    if proc.returncode != 0:
        return {}

    result: dict[int, tuple[str, int]] = {}
    commit_times: dict[str, int] = {}
    cur_sha = ""
    cur_line = 0

    for line in proc.stdout.splitlines():
        if (
            len(line) >= 40
            and line[40:41] == " "
            and all(c in "0123456789abcdef" for c in line[:40])
        ):
            parts = line.split()
            if len(parts) >= 3:
                cur_sha = parts[0]
                try:
                    cur_line = int(parts[2])
                except ValueError:
                    cur_line = 0
        elif line.startswith("author-time ") and cur_sha:
            with contextlib.suppress(ValueError):
                commit_times[cur_sha] = int(line.split(" ", 1)[1])
        elif line.startswith("\t") and cur_sha and cur_line > 0:
            ts = commit_times.get(cur_sha, 0)
            if ts > 0:
                result[cur_line] = (cur_sha, ts)
            cur_sha = ""
            cur_line = 0

    return result


def _git_recent_file_commits(
    root: Path, max_commits: int = 200
) -> tuple[int, dict[str, tuple[str, int]]]:
    """Batch-fetch commit count and latest (sha, ts) per file in a single git log call."""
    try:
        proc = subprocess.run(
            ["git", "log", f"-n{max_commits}", "--name-only", "--format=__COMMIT__ %H %ct"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=5.0,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return 0, {}
    if proc.returncode != 0:
        return 0, {}

    commit_count = 0
    file_commits: dict[str, tuple[str, int]] = {}
    cur_sha = ""
    cur_ts = 0

    for raw in proc.stdout.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("__COMMIT__ "):
            parts = line.split()
            if len(parts) == 3:
                cur_sha = parts[1]
                try:
                    cur_ts = int(parts[2])
                    commit_count += 1
                except ValueError:
                    cur_sha = ""
                    cur_ts = 0
            continue
        if cur_sha:
            norm = line.replace("\\", "/")
            if norm not in file_commits:
                file_commits[norm] = (cur_sha, cur_ts)

    return commit_count, file_commits


def find_agent_staleness_warnings(outcomes: list[Finding], index: FactIndex) -> list[Finding]:
    """Warn when verified claims in agent files reference code changed in newer commits."""
    if not (index.root / ".git").exists():
        return []

    agent_verified = [
        f
        for f in outcomes
        if f.status == "VERIFIED" and f.evidence and is_agent_file(f.claim.doc_path)
    ]
    if not agent_verified:
        return []

    commit_count, ev_cache = _git_recent_file_commits(index.root)
    if commit_count <= 1:
        # Shallow single-commit clone or brand new repo: cannot determine staleness
        return []

    blame_cache: dict[str, dict[int, tuple[str, int]]] = {}
    warnings: list[Finding] = []

    for f in agent_verified:
        doc_path = f.claim.doc_path
        if doc_path not in blame_cache:
            blame_cache[doc_path] = _git_blame_line_timestamps(index.root, doc_path)
        doc_meta = blame_cache[doc_path].get(f.claim.line_start)
        if not doc_meta:
            continue
        doc_sha, doc_ts = doc_meta
        if doc_sha.startswith("00000000"):
            continue

        for ev_file, ev_line in f.evidence:
            if (
                ev_file == doc_path
                or ev_file == "."
                or Path(ev_file).suffix.lower() in _DOC_EVIDENCE_EXTS
            ):
                continue
            ev_meta = ev_cache.get(ev_file)
            if not ev_meta:
                continue
            ev_sha, ev_ts = ev_meta
            if ev_sha != doc_sha and ev_ts > doc_ts:
                stale_claim = Claim.create(
                    kind=ClaimKind.CLI_COMMAND.value
                    if f.claim.kind == ClaimKind.CLI_COMMAND.value
                    else f.claim.kind,
                    doc_path=doc_path,
                    line_start=f.claim.line_start,
                    line_end=f.claim.line_end,
                    raw_text=f.claim.raw_text,
                    normalized=f.claim.normalized,
                    confidence=0.8,
                )
                warnings.append(
                    Finding(
                        claim=stale_claim,
                        status="BROKEN",
                        severity="warning",
                        message=(
                            f"agent file claim `{f.claim.normalized}` may be stale: "
                            f"`{ev_file}` changed more recently than "
                            f"{doc_path}:{f.claim.line_start}"
                        ),
                        evidence=[(ev_file, ev_line)],
                    )
                )
                break

    return warnings
