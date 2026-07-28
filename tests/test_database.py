import tempfile
import time
from pathlib import Path

import pytest

from pixel.storage import BrowserVisit, KeyboardStat, ScreenshotRecord, WindowEvent
from pixel.storage.database import Database


@pytest.fixture
def db():
    with tempfile.TemporaryDirectory() as d:
        db = Database(Path(d) / "test.db")
        yield db
        db.close()


def test_schema_creates_tables(db):
    conn = db._read_conn()
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert {"sessions", "window_events", "keyboard_stats", "screenshots", "browser_visits"}.issubset(tables)


def test_start_and_end_session(db):
    sid = db.start_session(12345)
    assert sid == 1
    db.end_session(sid)
    conn = db._read_conn()
    row = conn.execute("SELECT ended_at FROM sessions WHERE id = ?", (sid,)).fetchone()
    assert row[0] is not None


def test_push_window_event(db):
    sid = db.start_session(1)
    now = time.time()
    db.push(WindowEvent(session_id=sid, started_at=now, ended_at=now + 5,
                        app_name="code", wm_class="code", title="main.py"))
    time.sleep(0.1)
    db.flush()
    rows = db.get_window_events(now - 1, now + 10)
    assert len(rows) == 1
    assert rows[0]["app_name"] == "code"


def test_push_keyboard_stat(db):
    sid = db.start_session(1)
    now = time.time()
    db.push(KeyboardStat(session_id=sid, interval_start=now, interval_end=now + 60,
                         key_count=100, mouse_clicks=5, mouse_moves=200, active_seconds=45))
    time.sleep(0.1)
    db.flush()
    rows = db.get_keyboard_stats(now - 1, now + 100)
    assert len(rows) == 1
    assert rows[0]["key_count"] == 100


def test_push_screenshot_record(db):
    sid = db.start_session(1)
    now = time.time()
    db.push(ScreenshotRecord(session_id=sid, captured_at=now, file_path="/tmp/shot.jpg",
                              thumbnail_path="/tmp/thumb.jpg", width=1920, height=1080, file_size=50000))
    time.sleep(0.1)
    db.flush()
    rows = db.get_screenshots(now - 1, now + 10)
    assert len(rows) == 1
    assert rows[0]["width"] == 1920


def test_push_browser_visit(db):
    sid = db.start_session(1)
    now = time.time()
    db.push(BrowserVisit(session_id=sid, visited_at=now, url="https://github.com",
                          domain="github.com", title="GitHub", source="firefox"))
    time.sleep(0.1)
    db.flush()
    rows = db.get_browser_visits(now - 1, now + 10)
    assert len(rows) == 1
    assert rows[0]["domain"] == "github.com"


def test_browser_visit_dedup(db):
    sid = db.start_session(1)
    now = time.time()
    visit = BrowserVisit(session_id=sid, visited_at=now, url="https://github.com",
                          domain="github.com", title="GitHub", source="firefox")
    db.push(visit)
    db.push(visit)  # duplicate
    time.sleep(0.1)
    db.flush()
    rows = db.get_browser_visits(now - 1, now + 10)
    assert len(rows) == 1


def test_wal_mode(db):
    conn = db._read_conn()
    mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
    assert mode == "wal"
