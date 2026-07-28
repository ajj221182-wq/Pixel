import datetime
import tempfile
import time
from pathlib import Path

import pytest

from pixel.config import Config
from pixel.storage import BrowserVisit, KeyboardStat, ScreenshotRecord, WindowEvent
from pixel.storage.database import Database
from pixel.reports.generator import generate_report, _format_duration, _compute_productivity_score


def test_format_duration():
    assert _format_duration(0) == "0m"
    assert _format_duration(60) == "1m"
    assert _format_duration(3600) == "1h 0m"
    assert _format_duration(5400) == "1h 30m"


def test_productivity_score_zero():
    score = _compute_productivity_score(0, 0, [])
    assert score == 0


def test_productivity_score_full():
    # 8h active, 5000+ keys, all in focused bursts
    events = [{"duration": 3600} for _ in range(10)]
    score = _compute_productivity_score(8.0, 10000, events)
    assert score == 100


@pytest.fixture
def populated_db():
    with tempfile.TemporaryDirectory() as d:
        cfg = Config()
        cfg.data_dir = Path(d)
        cfg.__post_init__()

        db = Database(cfg.db_path)
        sid = db.start_session(1)

        today = datetime.date.today()
        day_start = datetime.datetime(today.year, today.month, today.day, 9, 0).timestamp()

        # Window events
        db.push(WindowEvent(session_id=sid, started_at=day_start,
                             ended_at=day_start + 3600, app_name="code",
                             wm_class="code", title="project.py"))
        db.push(WindowEvent(session_id=sid, started_at=day_start + 3600,
                             ended_at=day_start + 5400, app_name="firefox",
                             wm_class="firefox", title="GitHub"))

        # Keyboard stats
        db.push(KeyboardStat(session_id=sid, interval_start=day_start,
                              interval_end=day_start + 60, key_count=500,
                              mouse_clicks=30, mouse_moves=1000, active_seconds=55))

        # Browser visit
        db.push(BrowserVisit(session_id=sid, visited_at=day_start + 1800,
                              url="https://github.com", domain="github.com",
                              title="GitHub", source="firefox"))

        time.sleep(0.15)
        db.flush()

        yield cfg, db

        db.close()


def test_generate_report(populated_db):
    cfg, db = populated_db
    db.close()

    path = generate_report(datetime.date.today(), cfg)
    assert path.exists()
    html = path.read_text()

    assert "code" in html
    assert "firefox" in html
    assert "github.com" in html
    assert "chart_data_json" not in html  # data island should be rendered
    assert "Chart" in html  # Chart.js referenced


def test_report_contains_summary_fields(populated_db):
    cfg, db = populated_db
    db.close()

    path = generate_report(datetime.date.today(), cfg)
    html = path.read_text()

    assert "Tracked Time" in html
    assert "Productivity" in html
    assert "Apps Used" in html
