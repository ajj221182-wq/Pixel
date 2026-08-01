import sqlite3
import time
from pathlib import Path

from pixel.support.keywords import extract_keywords

_SCHEMA = """
CREATE TABLE IF NOT EXISTS incidents (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at REAL    NOT NULL,
    issue      TEXT    NOT NULL,
    solution   TEXT    NOT NULL,
    tags       TEXT    NOT NULL DEFAULT ''
);

CREATE VIRTUAL TABLE IF NOT EXISTS incidents_fts USING fts5(
    issue, solution, tags, content='incidents', content_rowid='id'
);

CREATE TRIGGER IF NOT EXISTS incidents_ai AFTER INSERT ON incidents BEGIN
    INSERT INTO incidents_fts(rowid, issue, solution, tags)
    VALUES (new.id, new.issue, new.solution, new.tags);
END;

CREATE TRIGGER IF NOT EXISTS incidents_ad AFTER DELETE ON incidents BEGIN
    INSERT INTO incidents_fts(incidents_fts, rowid, issue, solution, tags)
    VALUES ('delete', old.id, old.issue, old.solution, old.tags);
END;

CREATE TRIGGER IF NOT EXISTS incidents_au AFTER UPDATE ON incidents BEGIN
    INSERT INTO incidents_fts(incidents_fts, rowid, issue, solution, tags)
    VALUES ('delete', old.id, old.issue, old.solution, old.tags);
    INSERT INTO incidents_fts(rowid, issue, solution, tags)
    VALUES (new.id, new.issue, new.solution, new.tags);
END;
"""


class KnowledgeBase:
    """A local, searchable log of past production incidents and how they were
    resolved, so similar future issues surface the fix that already worked."""

    def __init__(self, db_path: Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path))
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def add(self, issue: str, solution: str, tags: list[str] | None = None) -> int:
        cur = self._conn.execute(
            "INSERT INTO incidents (created_at, issue, solution, tags) VALUES (?, ?, ?, ?)",
            (time.time(), issue, solution, ",".join(tags or [])),
        )
        self._conn.commit()
        return cur.lastrowid

    def search(self, query: str, limit: int = 5) -> list[dict]:
        keywords = extract_keywords(query)
        if not keywords:
            return []
        fts_query = " OR ".join(f'"{kw}"' for kw in keywords)
        rows = self._conn.execute(
            "SELECT i.id, i.created_at, i.issue, i.solution, i.tags, "
            "bm25(incidents_fts) AS rank "
            "FROM incidents_fts JOIN incidents i ON i.id = incidents_fts.rowid "
            "WHERE incidents_fts MATCH ? ORDER BY rank LIMIT ?",
            (fts_query, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    def list_recent(self, limit: int = 20) -> list[dict]:
        rows = self._conn.execute(
            "SELECT * FROM incidents ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]

    def close(self):
        self._conn.close()
