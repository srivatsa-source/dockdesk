"""Mine fresh head-stale time-travel cases from the Step 5a removal sample.

Independent of DockDesk's current `--since` findings: starts from the 176
selected removal commits, extracts removed paths/flags/env tokens from their
diffs, then checks the repo's current HEAD documentation for lines that still
reference those removed identifiers while they are absent from HEAD code/tree.
Each candidate is a fresh (untuned) verified stale doc line paired with the
removal commit; auditing happens separately before the recall run.
"""

from __future__ import annotations

import json
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
ITEMS = ROOT / "eval" / "postgate_since_fresh_commits.json"
OUT = ROOT / "eval" / "postgate_tt_head_candidates.json"
DOC_EXTS = {".md", ".mdx", ".rst", ".txt", ".mdc", ".markdown", ".adoc"}
SKIP_DOC_NAMES = (
    "changelog", "changes", "history", "news", "releases", "release-notes",
)


def _git(repo: Path, *args: str, timeout: float = 60.0) -> subprocess.CompletedProcess[str]:
    import os

    env = dict(os.environ)
    env["GIT_NO_LAZY_FETCH"] = "1"
    return subprocess.run(
        ["git", "-c", "core.quotepath=false", "-C", str(repo), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=timeout, check=False, env=env,
    )


def _is_doc(path: str) -> bool:
    low = Path(path).name.lower()
    if any(low.startswith(n) for n in SKIP_DOC_NAMES):
        return False
    if low in {"readme", "readme.rst", "readme.md"}:
        return True
    return Path(path).suffix.lower() in DOC_EXTS


def _doc_files(repo: Path) -> list[str]:
    proc = _git(repo, "ls-files")
    out = []
    for raw in proc.stdout.splitlines():
        p = raw.strip()
        if p and _is_doc(p):
            out.append(p)
    return sorted(out)


def main() -> int:
    from dockdesk.diff_since import (
        _collect_hunk_candidates,
        _collect_path_removals,
        _parse_unified_diff,
        _reference_for,
        _token_exists_in_worktree,
    )

    items = json.loads(ITEMS.read_text(encoding="utf-8"))
    by_repo: dict[str, list[dict[str, Any]]] = {}
    for it in items:
        by_repo.setdefault(it["repo"], []).append(it)

    candidates: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    for slug, repo_items in by_repo.items():
        clone_rel = repo_items[0]["clone_rel"]
        repo = ROOT / clone_rel
        if not (repo / ".git").exists():
            continue
        docs = _doc_files(repo)
        doc_lines: list[tuple[str, list[str]]] = []
        for rel in docs:
            try:
                text = (repo / rel).read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            doc_lines.append((rel, text.splitlines()))
        doc_blob = "\n".join("\n".join(lines) for _, lines in doc_lines)
        repo_removed: dict[tuple[str, str], dict[str, Any]] = {}
        for it in repo_items:
            sha = it["sha"]
            d = _git(repo, "diff", "-M", "--unified=0", "--no-color", f"{sha}^", sha)
            if d.returncode != 0:
                continue
            diffs = _parse_unified_diff(d.stdout)
            for cat, toks in _collect_hunk_candidates(diffs).items():
                for tok in toks:
                    key = (cat, tok.token)
                    prev = repo_removed.get(key)
                    if prev is None or sha < prev["rem_sha"]:
                        repo_removed[key] = {
                            "category": cat,
                            "token": tok.token,
                            "kind": tok.kind,
                            "probes": list(tok.probes),
                            "new_token": tok.new_token,
                            "rem_sha": sha,
                            "diff_file": tok.diff_file,
                            "diff_line": tok.diff_line,
                            "removed_line": "",
                        }
            for tok in _collect_path_removals(repo, diffs):
                key = ("path", tok.token)
                prev = repo_removed.get(key)
                if prev is None or sha < prev["rem_sha"]:
                    repo_removed[key] = {
                        "category": "path",
                        "token": tok.token,
                        "kind": tok.kind,
                        "probes": list(tok.probes),
                        "new_token": tok.new_token,
                        "old_path": tok.old_path,
                        "new_path": tok.new_path,
                        "rem_sha": sha,
                        "diff_file": tok.diff_file,
                        "diff_line": tok.diff_line,
                        "removed_line": "",
                    }
        for _key, info in sorted(repo_removed.items(), key=lambda kv: kv[1]["token"]):
            cat = info["category"]
            token = info["token"]
            if cat in ("flag", "env") and _token_exists_in_worktree(repo, token):
                continue
            if not any(p in doc_blob for p in info["probes"]):
                continue
            # Build a lightweight _Removed-compatible object once.
            from dockdesk.diff_since import _Removed

            tok_obj = _Removed(
                category=cat,
                token=token,
                kind=info["kind"],
                diff_file=info["diff_file"],
                diff_line=info["diff_line"],
                new_token=info.get("new_token"),
                old_path=info.get("old_path"),
                new_path=info.get("new_path"),
                probes=tuple(info["probes"]),
            )
            for rel, lines in doc_lines:
                if not any(p in "\n".join(lines) for p in info["probes"]):
                    continue
                for line_no, line in enumerate(lines, start=1):
                    # line-level probe fast check for path matches
                    if cat == "path" and not any(p in line for p in info["probes"]):
                        continue
                    match = _reference_for(line, tok_obj, rel)
                    if match is None:
                        continue
                    matched_text, new_text = match
                    is_ext = any(
                        s in line
                        for s in ("https://github.com/", "http://github.com/")
                    )
                    cand = {
                        "repo_slug": slug,
                        "clone_rel": clone_rel,
                        "rem_sha": info["rem_sha"],
                        "category": cat,
                        "kind": info["kind"],
                        "token": token,
                        "matched_text": matched_text,
                        "new_token": new_text or None,
                        "doc_path": rel,
                        "line": line_no,
                        "line_text": line.strip(),
                        "diff_file": info["diff_file"],
                        "diff_line": info["diff_line"],
                        "probes": info["probes"],
                        "external_url_line": is_ext,
                    }
                    if is_ext:
                        excluded.append(cand)
                    else:
                        candidates.append(cand)
        mine_count = sum(1 for c in candidates if c["repo_slug"] == slug)
        print(f"HEAD-CAND {slug:35s} candidates={mine_count:3d}", flush=True)

    OUT.write_text(json.dumps(candidates, indent=2) + "\n", encoding="utf-8")
    (ROOT / "eval" / "postgate_tt_head_excluded.json").write_text(
        json.dumps(excluded, indent=2) + "\n", encoding="utf-8"
    )
    print(f"total candidates={len(candidates)} repos={len({c['repo_slug'] for c in candidates})}")
    print("by category:", dict(Counter(c["category"] for c in candidates)))
    print("by repo:", dict(Counter(c["repo_slug"] for c in candidates)))
    print(f"external_url_lines excluded={len(excluded)}")
    for c in candidates[:30]:
        line_text = c["line_text"][:90].encode("ascii", "replace").decode()
        print(
            " ", c["repo_slug"], c["rem_sha"][:8], c["category"], c["token"],
            "|", c["doc_path"], c["line"], "|", line_text,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
