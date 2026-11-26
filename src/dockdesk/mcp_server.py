"""Optional MCP server (`dockdesk mcp`) exposing doc verification tools over stdio."""

from __future__ import annotations

import contextlib
import os
from pathlib import Path
from typing import Any, Optional

from dockdesk.config import load_config
from dockdesk.discovery import Discovery
from dockdesk.extract.claims import Claim
from dockdesk.extract.markdown import extract_claims_from_file
from dockdesk.facts.index import FactIndex
from dockdesk.store import LinkStore
from dockdesk.verify.engine import verify_claims


def _scan_workspace(
    workspace: str = ".",
    paths: Optional[list[str]] = None,
) -> tuple[Path, list[Claim], FactIndex, list[Any], list[Path]]:
    root = Path(workspace).resolve()
    cfg = load_config(root)
    discovered = Discovery(
        root_dir=root,
        include_patterns=cfg.include or None,
        exclude_patterns=cfg.exclude or None,
        respect_gitignore=cfg.respect_gitignore,
    ).discover()

    doc_files = discovered.doc_files
    if paths:
        selected: list[Path] = []
        for p in paths:
            cand = (root / p).resolve() if not Path(p).is_absolute() else Path(p).resolve()
            if cand.is_file() and cand not in selected:
                selected.append(cand)
            elif cand.is_dir():
                for df in doc_files:
                    if (df == cand or cand in df.parents) and df not in selected:
                        selected.append(df)
        doc_files = sorted(selected)

    index = FactIndex.build(root, discovered.code_files, extra_cli_names=cfg.cli_names)
    claims: list[Claim] = []
    for doc in doc_files:
        claims.extend(extract_claims_from_file(doc, root, cli_names=index.cli_names))

    result = verify_claims(claims, index, config=cfg)

    scanned_rels = set()
    for doc in doc_files:
        with contextlib.suppress(ValueError):
            scanned_rels.add(doc.resolve().relative_to(root).as_posix())
    with LinkStore(root) as store:
        store.save_run(claims, result.all_outcomes, index, scanned_rels)

    return root, claims, index, result.findings, doc_files


def run_verify_docs(
    paths: Optional[list[str]] = None,
    workspace: str = ".",
) -> dict[str, Any]:
    """Verify documentation and agent instruction claims against repository code."""
    _, claims, _, findings, doc_files = _scan_workspace(workspace=workspace, paths=paths)
    return {
        "doc_files": len(doc_files),
        "total_claims": len(claims),
        "errors": sum(1 for f in findings if f.severity == "error"),
        "warnings": sum(1 for f in findings if f.severity == "warning"),
        "findings": [
            {
                "id": f.claim.id,
                "kind": f.claim.kind,
                "severity": f.severity,
                "doc_path": f.claim.doc_path,
                "line_start": f.claim.line_start,
                "line_end": f.claim.line_end,
                "normalized": f.claim.normalized,
                "message": f.message,
                "evidence": [{"file": ef, "line": el} for ef, el in f.evidence],
            }
            for f in findings
        ],
    }


def run_claims_for_symbol(
    symbol_or_file: str,
    workspace: str = ".",
) -> dict[str, Any]:
    """Return all documentation claims referencing a symbol, flag, env var, or file path."""
    root = Path(workspace).resolve()
    store_path = root / ".dockdesk" / "index.sqlite"
    if not store_path.is_file():
        _scan_workspace(workspace=workspace, paths=None)
    with LinkStore(root) as store:
        matches = store.query_claims_for_symbol(symbol_or_file)
    return {
        "query": symbol_or_file,
        "count": len(matches),
        "claims": matches,
    }


def run_suggest_doc_fixes(
    paths: Optional[list[str]] = None,
    workspace: str = ".",
) -> dict[str, Any]:
    """Return deterministic fix suggestions for broken documentation claims."""
    _, _, _, findings, _ = _scan_workspace(workspace=workspace, paths=paths)
    suggestions = [
        {
            "claim_id": f.claim.id,
            "kind": f.claim.kind,
            "file": f.suggestion.file,
            "line_start": f.suggestion.line_start,
            "line_end": f.suggestion.line_end,
            "old_text": f.suggestion.old_text,
            "new_text": f.suggestion.new_text,
            "description": f.suggestion.description,
        }
        for f in findings
        if f.suggestion is not None
    ]
    return {"count": len(suggestions), "suggestions": suggestions}


def create_mcp_server(default_workspace: str = ".") -> Any:
    """Build the DockDesk MCP server instance (supports `mcp>=2` and `mcp<2`)."""
    server: Any
    try:
        from mcp.server.mcpserver import MCPServer

        server = MCPServer("dockdesk")
    except ImportError:
        try:
            import importlib

            fastmcp_mod = importlib.import_module("mcp.server.fastmcp")
            server = fastmcp_mod.FastMCP("dockdesk")
        except Exception as exc:
            raise RuntimeError(
                "MCP extra is not installed. Install with: pip install 'dockdesk[mcp]'"
            ) from exc

    def _ws(workspace: Optional[str]) -> str:
        return workspace or os.environ.get("DOCKDESK_WORKSPACE", default_workspace)

    def verify_docs(
        paths: Optional[list[str]] = None,
        workspace: Optional[str] = None,
    ) -> dict[str, Any]:
        """Verify documentation and agent instruction claims against the repository code."""
        return run_verify_docs(paths=paths, workspace=_ws(workspace))

    def claims_for_symbol(
        symbol_or_file: str,
        workspace: Optional[str] = None,
    ) -> dict[str, Any]:
        """Find all documentation claims that reference a symbol, flag, env var, or file."""
        return run_claims_for_symbol(symbol_or_file=symbol_or_file, workspace=_ws(workspace))

    def suggest_doc_fixes(
        paths: Optional[list[str]] = None,
        workspace: Optional[str] = None,
    ) -> dict[str, Any]:
        """Return deterministic fix suggestions for broken claims in docs and agent files."""
        return run_suggest_doc_fixes(paths=paths, workspace=_ws(workspace))

    server.add_tool(verify_docs)
    server.add_tool(claims_for_symbol)
    server.add_tool(suggest_doc_fixes)
    return server


def serve_stdio(workspace: str = ".") -> None:
    """Start the DockDesk MCP server over stdio."""
    server = create_mcp_server(default_workspace=workspace)
    server.run(transport="stdio")
