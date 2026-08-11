#!/usr/bin/env python3
"""One-off migration of an existing pixel.db (SQLite) into Azure Cosmos DB.

Usage:
    python scripts/migrate_sqlite_to_cosmos.py [--db PATH] [--database-name pixel]

Cosmos credentials are read from PIXEL_COSMOS_ENDPOINT / PIXEL_COSMOS_KEY
(or --endpoint/--key), matching pixel's own configuration. See
docs/cosmos-migration.md for how to provision the free-tier account.
"""
import argparse
import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pixel.storage import BrowserVisit, KeyboardStat, ScreenshotRecord, WindowEvent
from pixel.storage.cosmos_database import CosmosDatabase


def _rows(conn: sqlite3.Connection, table: str) -> list[dict]:
    return [dict(r) for r in conn.execute(f"SELECT * FROM {table}").fetchall()]


def migrate(db_path: Path, endpoint: str, key: str, database_name: str):
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row

    cosmos = CosmosDatabase(endpoint, key, database_name)

    sessions = _rows(conn, "sessions")
    print(f"Migrating {len(sessions)} session(s)...")
    session_id_map: dict[int, int] = {}
    for s in sessions:
        new_id = cosmos.import_session(s["started_at"], s["ended_at"], s["pid"], s["version"])
        session_id_map[s["id"]] = new_id

    def _migrate(table: str, cls):
        rows = _rows(conn, table)
        print(f"Migrating {len(rows)} row(s) from {table}...")
        for r in rows:
            r = dict(r)
            r["session_id"] = session_id_map.get(r["session_id"], r["session_id"])
            r.pop("id", None)
            r.pop("duration", None)  # SQLite-generated virtual column
            cosmos.push(cls(**r))

    _migrate("window_events", WindowEvent)
    _migrate("keyboard_stats", KeyboardStat)
    _migrate("screenshots", ScreenshotRecord)
    _migrate("browser_visits", BrowserVisit)

    cosmos.close()
    conn.close()
    print("Migration complete.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--db", type=Path, default=Path.home() / ".local/share/pixel/pixel.db",
                        help="Path to the existing pixel.db SQLite file")
    parser.add_argument("--endpoint", default=os.environ.get("PIXEL_COSMOS_ENDPOINT", ""),
                        help="Cosmos DB account endpoint (default: $PIXEL_COSMOS_ENDPOINT)")
    parser.add_argument("--key", default=os.environ.get("PIXEL_COSMOS_KEY", ""),
                        help="Cosmos DB account key (default: $PIXEL_COSMOS_KEY)")
    parser.add_argument("--database-name", default="pixel", help="Cosmos database name")
    args = parser.parse_args()

    if not args.db.exists():
        sys.exit(f"SQLite database not found: {args.db}")
    if not args.endpoint or not args.key:
        sys.exit("Cosmos endpoint/key required (--endpoint/--key or "
                  "PIXEL_COSMOS_ENDPOINT/PIXEL_COSMOS_KEY env vars)")

    migrate(args.db, args.endpoint, args.key, args.database_name)


if __name__ == "__main__":
    main()
