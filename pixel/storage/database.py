import logging
import queue
import sqlite3
import threading
import time
from pathlib import Path

from pixel.storage import BrowserVisit, KeyboardStat, ScreenshotRecord, WindowEvent

log = logging.getLogger(__name__)

_SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA synchronous  = NORMAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS sessions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at REAL    NOT NULL,
    ended_at   REAL,
    pid        INTEGER NOT NULL,
    version    TEXT    NOT NULL DEFAULT '0.1.0'
);

CREATE TABLE IF NOT EXISTS window_events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES sessions(id),
    started_at REAL    NOT NULL,
    ended_at   REAL,
    app_name   TEXT    NOT NULL,
    wm_class   TEXT    NOT NULL DEFAULT '',
    title      TEXT    NOT NULL DEFAULT '',
    duration   REAL    GENERATED ALWAYS AS (
                   CASE WHEN ended_at IS NOT NULL
                        THEN ended_at - started_at
                        ELSE NULL END
               ) VIRTUAL
);

CREATE TABLE IF NOT EXISTS keyboard_stats (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id     INTEGER NOT NULL REFERENCES sessions(id),
    interval_start REAL    NOT NULL,
    interval_end   REAL    NOT NULL,
    key_count      INTEGER NOT NULL DEFAULT 0,
    mouse_clicks   INTEGER NOT NULL DEFAULT 0,
    mouse_moves    INTEGER NOT NULL DEFAULT 0,
    active_seconds INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS screenshots (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id     INTEGER NOT NULL REFERENCES sessions(id),
    captured_at    REAL    NOT NULL,
    file_path      TEXT    NOT NULL,
    thumbnail_path TEXT,
    width          INTEGER NOT NULL DEFAULT 0,
    height         INTEGER NOT NULL DEFAULT 0,
    file_size      INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS browser_visits (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES sessions(id),
    visited_at REAL    NOT NULL,
    url        TEXT    NOT NULL,
    domain     TEXT    NOT NULL DEFAULT '',
    title      TEXT    NOT NULL DEFAULT '',
    source     TEXT    NOT NULL DEFAULT 'unknown',
    UNIQUE(visited_at, url)
);

CREATE INDEX IF NOT EXISTS idx_window_started  ON window_events(started_at);
CREATE INDEX IF NOT EXISTS idx_window_app      ON window_events(app_name, started_at);
CREATE INDEX IF NOT EXISTS idx_keyboard_start  ON keyboard_stats(interval_start);
CREATE INDEX IF NOT EXISTS idx_screenshot_time ON screenshots(captured_at);
CREATE INDEX IF NOT EXISTS idx_browser_visited ON browser_visits(visited_at);
CREATE INDEX IF NOT EXISTS idx_browser_domain  ON browser_visits(domain, visited_at);
"""

_SENTINEL = object()


class Database:
    def __init__(self, db_path: Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._db_path = db_path
        self._queue: queue.SimpleQueue = queue.SimpleQueue()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.executescript(_SCHEMA)
        self._conn.commit()
        self._writer_thread = threading.Thread(
            target=self._writer_loop, name="pixel-db-writer", daemon=True
        )
        self._writer_thread.start()

    def start_session(self, pid: int) -> int:
        cur = self._conn.execute(
            "INSERT INTO sessions (started_at, pid) VALUES (?, ?)",
            (time.time(), pid),
        )
        self._conn.commit()
        return cur.lastrowid

    def end_session(self, session_id: int):
        self._conn.execute(
            "UPDATE sessions SET ended_at = ? WHERE id = ?",
            (time.time(), session_id),
        )
        self._conn.commit()

    def close_window_event(self, event_id: int, ended_at: float):
        self._queue.put(("close_window", event_id, ended_at))

    def push(self, event):
        self._queue.put(event)

    def flush(self):
        sentinel = object()
        self._queue.put(("flush_sync", sentinel))
        # Wait until the writer processes past this point
        deadline = time.time() + 5.0
        while time.time() < deadline:
            # Drain by checking if queue is empty after the sentinel was consumed
            time.sleep(0.05)
            if self._queue.empty():
                break

    def close(self):
        self.flush()
        self._queue.put(_SENTINEL)
        self._writer_thread.join(timeout=5)
        self._conn.close()

    def _writer_loop(self):
        while True:
            items = []
            try:
                item = self._queue.get(timeout=2.0)
            except queue.Empty:
                continue

            if item is _SENTINEL:
                break

            items.append(item)
            # Drain remaining items
            while True:
                try:
                    nxt = self._queue.get_nowait()
                    if nxt is _SENTINEL:
                        self._flush_items(items)
                        return
                    items.append(nxt)
                except queue.Empty:
                    break

            self._flush_items(items)

    def _flush_items(self, items):
        if not items:
            return
        try:
            for item in items:
                if isinstance(item, WindowEvent):
                    self._conn.execute(
                        "INSERT INTO window_events (session_id, started_at, ended_at, app_name, wm_class, title) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (item.session_id, item.started_at, item.ended_at,
                         item.app_name, item.wm_class, item.title),
                    )
                elif isinstance(item, KeyboardStat):
                    self._conn.execute(
                        "INSERT INTO keyboard_stats (session_id, interval_start, interval_end, "
                        "key_count, mouse_clicks, mouse_moves, active_seconds) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (item.session_id, item.interval_start, item.interval_end,
                         item.key_count, item.mouse_clicks, item.mouse_moves, item.active_seconds),
                    )
                elif isinstance(item, ScreenshotRecord):
                    self._conn.execute(
                        "INSERT INTO screenshots (session_id, captured_at, file_path, thumbnail_path, "
                        "width, height, file_size) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (item.session_id, item.captured_at, item.file_path, item.thumbnail_path,
                         item.width, item.height, item.file_size),
                    )
                elif isinstance(item, BrowserVisit):
                    self._conn.execute(
                        "INSERT OR IGNORE INTO browser_visits (session_id, visited_at, url, domain, title, source) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (item.session_id, item.visited_at, item.url, item.domain, item.title, item.source),
                    )
                elif isinstance(item, tuple) and item[0] == "close_window":
                    _, event_id, ended_at = item
                    self._conn.execute(
                        "UPDATE window_events SET ended_at = ? WHERE id = ?",
                        (ended_at, event_id),
                    )
                elif isinstance(item, tuple) and item[0] == "close_open_windows":
                    _, session_id, started_at, ended_at = item
                    self._conn.execute(
                        "UPDATE window_events SET ended_at = ? "
                        "WHERE session_id = ? AND started_at = ? AND ended_at IS NULL",
                        (ended_at, session_id, started_at),
                    )
                elif isinstance(item, tuple) and item[0] == "flush_sync":
                    pass  # marker consumed; continue
            self._conn.commit()
        except Exception:
            log.exception("DB writer error")

    # ── Read methods (open separate read-only connections) ──────────────────

    def _read_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(f"file:{self._db_path}?mode=ro", uri=True, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def get_window_events(self, day_start: float, day_end: float) -> list[dict]:
        with self._read_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM window_events WHERE started_at < ? AND (ended_at > ? OR ended_at IS NULL) "
                "ORDER BY started_at",
                (day_end, day_start),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_keyboard_stats(self, day_start: float, day_end: float) -> list[dict]:
        with self._read_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM keyboard_stats WHERE interval_start >= ? AND interval_start < ? ORDER BY interval_start",
                (day_start, day_end),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_screenshots(self, day_start: float, day_end: float) -> list[dict]:
        with self._read_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM screenshots WHERE captured_at >= ? AND captured_at < ? ORDER BY captured_at",
                (day_start, day_end),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_browser_visits(self, day_start: float, day_end: float) -> list[dict]:
        with self._read_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM browser_visits WHERE visited_at >= ? AND visited_at < ? ORDER BY visited_at",
                (day_start, day_end),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_sessions(self, day_start: float, day_end: float) -> list[dict]:
        with self._read_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM sessions WHERE started_at < ? AND (ended_at > ? OR ended_at IS NULL) "
                "ORDER BY started_at",
                (day_end, day_start),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_last_event_time(self) -> float | None:
        with self._read_conn() as conn:
            row = conn.execute(
                "SELECT MAX(started_at) FROM window_events"
            ).fetchone()
        return row[0] if row else None
