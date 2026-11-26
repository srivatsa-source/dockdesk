"""SQLite-backed link store (`.dockdesk/index.sqlite`) mapping claims to code evidence."""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path
from typing import Any

from dockdesk.extract.claims import Claim
from dockdesk.facts.index import FactIndex
from dockdesk.models import Finding

STORE_REL_PATH = Path(".dockdesk") / "index.sqlite"


def _file_hash(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    except OSError:
        return ""


class LinkStore:
    """Persistent SQLite WAL store linking documentation claims to code evidence."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.db_path = self.root / STORE_REL_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS claims (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                doc_path TEXT NOT NULL,
                line_start INTEGER NOT NULL,
                line_end INTEGER NOT NULL,
                raw_text TEXT NOT NULL,
                normalized TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS claim_links (
                claim_id TEXT NOT NULL,
                fact_kind TEXT NOT NULL,
                fact_name TEXT NOT NULL,
                evidence_file TEXT NOT NULL,
                evidence_line INTEGER NOT NULL,
                content_hash TEXT NOT NULL,
                PRIMARY KEY (claim_id, evidence_file, evidence_line, fact_name)
            );
            CREATE TABLE IF NOT EXISTS file_hashes (
                file_path TEXT PRIMARY KEY,
                content_hash TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_links_ev_file ON claim_links(evidence_file);
            CREATE INDEX IF NOT EXISTS idx_links_fact_name ON claim_links(fact_name);
            CREATE INDEX IF NOT EXISTS idx_claims_doc_path ON claims(doc_path);
            """
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> LinkStore:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def save_run(
        self,
        claims: list[Claim],
        outcomes: list[Finding],
        index: FactIndex,
        doc_paths_scanned: set[str],
    ) -> None:
        """Persist extracted claims and their evidence links for scanned doc files."""
        outcome_by_claim: dict[str, Finding] = {}
        for f in outcomes:
            outcome_by_claim[f.claim.id] = f

        hash_by_file: dict[str, str] = {}
        for fact in index.facts:
            if fact.file and fact.file not in hash_by_file:
                hash_by_file[fact.file] = fact.content_hash

        with self._conn:
            for doc_rel in doc_paths_scanned:
                self._conn.execute(
                    "DELETE FROM claim_links WHERE claim_id IN "
                    "(SELECT id FROM claims WHERE doc_path = ?)",
                    (doc_rel,),
                )
                self._conn.execute("DELETE FROM claims WHERE doc_path = ?", (doc_rel,))

            for claim in claims:
                self._conn.execute(
                    """
                    INSERT OR REPLACE INTO claims
                    (id, kind, doc_path, line_start, line_end, raw_text, normalized)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        claim.id,
                        claim.kind,
                        claim.doc_path,
                        claim.line_start,
                        claim.line_end,
                        claim.raw_text,
                        claim.normalized,
                    ),
                )

                ev_list: list[tuple[str, int]] = []
                finding = outcome_by_claim.get(claim.id)
                if finding and finding.evidence:
                    ev_list = finding.evidence
                elif claim.kind in ("file_path", "link"):
                    target = claim.normalized.split("#", 1)[0].rstrip("/")
                    if target and target != ".":
                        ev_list = [(target, 1)]

                for ev_file, ev_line in ev_list:
                    chash = hash_by_file.get(ev_file) or _file_hash(self.root / ev_file)
                    self._conn.execute(
                        """
                        INSERT OR REPLACE INTO claim_links
                        (claim_id, fact_kind, fact_name, evidence_file, evidence_line, content_hash)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (claim.id, claim.kind, claim.normalized, ev_file, ev_line, chash),
                    )

            for fpath, chash in hash_by_file.items():
                self._conn.execute(
                    "INSERT OR REPLACE INTO file_hashes (file_path, content_hash) VALUES (?, ?)",
                    (fpath, chash),
                )

    def query_claims_for_symbol(self, symbol_or_file: str) -> list[dict[str, Any]]:
        """Find all stored doc claims referencing a symbol, flag, env var, or file path."""
        needle = symbol_or_file.strip().lstrip("./")
        like_pat = f"%{needle}%"
        rows = self._conn.execute(
            """
            SELECT DISTINCT
                c.id, c.kind, c.doc_path, c.line_start, c.line_end,
                c.raw_text, c.normalized,
                COALESCE(l.evidence_file, '') AS evidence_file,
                COALESCE(l.evidence_line, 0) AS evidence_line
            FROM claims c
            LEFT JOIN claim_links l ON c.id = l.claim_id
            WHERE c.normalized = ?
               OR c.normalized LIKE ?
               OR c.raw_text LIKE ?
               OR l.fact_name = ?
               OR l.evidence_file = ?
               OR l.evidence_file LIKE ?
            ORDER BY c.doc_path, c.line_start, c.kind
            """,
            (needle, like_pat, like_pat, needle, needle, like_pat),
        ).fetchall()
        return [dict(r) for r in rows]

    def claims_for_changed_files(self, changed_files: set[str]) -> list[dict[str, Any]]:
        """Return stored claims whose doc_path or evidence_file is in `changed_files`."""
        if not changed_files:
            return []
        placeholders = ",".join("?" for _ in changed_files)
        params = list(changed_files) + list(changed_files)
        rows = self._conn.execute(
            f"""
            SELECT DISTINCT
                c.id, c.kind, c.doc_path, c.line_start, c.line_end,
                c.raw_text, c.normalized,
                COALESCE(l.evidence_file, '') AS evidence_file,
                COALESCE(l.evidence_line, 0) AS evidence_line
            FROM claims c
            LEFT JOIN claim_links l ON c.id = l.claim_id
            WHERE c.doc_path IN ({placeholders})
               OR l.evidence_file IN ({placeholders})
            ORDER BY c.doc_path, c.line_start
            """,
            params,
        ).fetchall()
        return [dict(r) for r in rows]
