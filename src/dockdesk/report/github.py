"""GitHub Actions reporter: workflow annotations, PR comment, and suggestion blocks."""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Optional

from dockdesk.models import Finding

COMMENT_MARKER = "<!-- dockdesk-pr-comment -->"


def _escape_annotation(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def format_github_annotations(findings: list[Finding]) -> str:
    """Format findings as GitHub Actions workflow command annotations."""
    lines: list[str] = []
    for f in findings:
        cmd = "error" if f.severity == "error" else "warning"
        title = f"dockdesk ({f.claim.kind})"
        msg = _escape_annotation(f.message)
        lines.append(
            f"::{cmd} file={f.claim.doc_path},line={f.claim.line_start},"
            f"endLine={f.claim.line_end},title={title}::{msg}"
        )
    return "\n".join(lines)


def _render_suggestion_block(finding: Finding, root: Path) -> Optional[str]:
    sug = finding.suggestion
    if sug is None or sug.line_start != sug.line_end:
        return None
    doc_file = root / sug.file
    if not doc_file.is_file():
        return None
    try:
        file_lines = doc_file.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return None
    idx = sug.line_start - 1
    if idx < 0 or idx >= len(file_lines):
        return None
    orig_line = file_lines[idx]
    if sug.old_text not in orig_line:
        return None
    fixed_line = orig_line.replace(sug.old_text, sug.new_text, 1)
    return (
        f"**`{sug.file}:{sug.line_start}`** — {sug.description}\n"
        f"```suggestion\n"
        f"{fixed_line}\n"
        f"```"
    )


def format_github_pr_comment(
    findings: list[Finding],
    doc_count: int,
    elapsed_seconds: float,
    root: Path,
) -> str:
    """Format a concise, updatable PR comment with GitHub suggestion blocks."""
    errors = sum(1 for f in findings if f.severity == "error")
    warnings = sum(1 for f in findings if f.severity == "warning")
    lines: list[str] = [
        COMMENT_MARKER,
        "### DockDesk",
        "",
        f"**{errors} error(s), {warnings} warning(s)** across {doc_count} doc file(s) "
        f"in {elapsed_seconds:.2f}s.",
        "",
    ]

    if not findings:
        lines.append("All checked documentation and agent instruction claims match the code.")
        return "\n".join(lines)

    lines.append("| Location | Severity | Rule | Message | Evidence |")
    lines.append("|---|---|---|---|---|")
    suggestion_blocks: list[str] = []

    for f in findings:
        loc = f"`{f.claim.doc_path}:{f.claim.line_start}`"
        ev = ", ".join(f"`{ef}:{el}`" for ef, el in f.evidence[:2]) if f.evidence else "—"
        msg = f.message.replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {loc} | {f.severity} | `{f.claim.kind}` | {msg} | {ev} |")
        block = _render_suggestion_block(f, root)
        if block:
            suggestion_blocks.append(block)

    if suggestion_blocks:
        lines.append("")
        lines.append("#### Deterministic Fix Suggestions")
        lines.append("")
        lines.extend(suggestion_blocks)

    return "\n".join(lines)


def upsert_pr_comment(
    repo: str,
    pr_number: int,
    body: str,
    token: str,
    api_url: str = "https://api.github.com",
) -> str:
    """Create or update the single DockDesk PR comment containing `COMMENT_MARKER`."""
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/json",
    }

    list_url = f"{api_url.rstrip('/')}/repos/{repo}/issues/{pr_number}/comments?per_page=100"
    req = urllib.request.Request(list_url, headers=headers, method="GET")
    existing_id: Optional[int] = None
    with urllib.request.urlopen(req, timeout=15) as resp:
        comments: Any = json.loads(resp.read().decode("utf-8"))
        if isinstance(comments, list):
            for c in comments:
                if isinstance(c, dict) and COMMENT_MARKER in str(c.get("body", "")):
                    existing_id = int(c["id"])
                    break

    payload = json.dumps({"body": body}).encode("utf-8")
    if existing_id is not None:
        patch_url = f"{api_url.rstrip('/')}/repos/{repo}/issues/comments/{existing_id}"
        wreq = urllib.request.Request(patch_url, data=payload, headers=headers, method="PATCH")
        with urllib.request.urlopen(wreq, timeout=15) as resp:
            resp.read()
        return f"updated:{existing_id}"

    post_url = f"{api_url.rstrip('/')}/repos/{repo}/issues/{pr_number}/comments"
    wreq = urllib.request.Request(post_url, data=payload, headers=headers, method="POST")
    with urllib.request.urlopen(wreq, timeout=15) as resp:
        created: Any = json.loads(resp.read().decode("utf-8"))
        cid = created.get("id", "") if isinstance(created, dict) else ""
        return f"created:{cid}"


def _cli_post_comment() -> int:  # pragma: no cover - invoked by action.yml
    if len(sys.argv) < 2:
        return 2
    body_path = Path(sys.argv[1])
    token = os.environ.get("GITHUB_TOKEN", "")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    event_path = os.environ.get("GITHUB_EVENT_PATH", "")
    api_url = os.environ.get("GITHUB_API_URL", "https://api.github.com")
    if not (token and repo and event_path and body_path.is_file()):
        return 0
    event = json.loads(Path(event_path).read_text(encoding="utf-8"))
    pr = event.get("pull_request") or {}
    pr_number = pr.get("number")
    if not pr_number:
        return 0
    body = body_path.read_text(encoding="utf-8")
    try:
        status = upsert_pr_comment(repo, int(pr_number), body, token, api_url=api_url)
        print(f"DockDesk PR comment {status}")
        return 0
    except urllib.error.URLError as exc:
        print(f"Warning: could not post DockDesk PR comment: {exc}", file=sys.stderr)
        return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_cli_post_comment())
