import base64
import datetime
import json
import logging
import sqlite3
import time
from pathlib import Path

from pixel import __version__
from pixel.config import Config

log = logging.getLogger(__name__)

PALETTE = [
    "#4e79a7", "#f28e2b", "#e15759", "#76b7b2", "#59a14f",
    "#edc948", "#b07aa1", "#ff9da7", "#9c755f", "#bab0ac",
    "#499894", "#86bcb6", "#e15759", "#ff9d9a", "#79706e",
]


def _format_duration(seconds: float) -> str:
    if seconds is None or seconds < 0:
        return "0m"
    seconds = int(seconds)
    h = seconds // 3600
    m = (seconds % 3600) // 60
    if h > 0:
        return f"{h}h {m}m"
    return f"{m}m"


def _day_bounds(d: datetime.date) -> tuple[float, float]:
    import calendar
    start = datetime.datetime(d.year, d.month, d.day, 0, 0, 0)
    end = datetime.datetime(d.year, d.month, d.day, 23, 59, 59)
    epoch = datetime.datetime(1970, 1, 1)
    utc_offset = datetime.datetime.now() - datetime.datetime.utcnow()
    start_ts = (start - utc_offset - epoch).total_seconds()
    end_ts = (end - utc_offset - epoch).total_seconds()
    return start_ts, end_ts


def _compute_productivity_score(total_active_hours: float, total_keys: int,
                                  window_events: list[dict]) -> int:
    base = min(total_active_hours / 8.0, 1.0) * 40
    key_score = min(total_keys / 5000, 1.0) * 30

    # Focus score: ratio of time in 10-min+ app stretches
    focus_score = 0.0
    if window_events:
        total_time = sum(e.get("duration") or 0 for e in window_events)
        focused_time = sum(
            (e.get("duration") or 0)
            for e in window_events
            if (e.get("duration") or 0) >= 600
        )
        if total_time > 0:
            focus_score = (focused_time / total_time) * 30

    return min(100, int(base + key_score + focus_score))


def generate_report(report_date: datetime.date, config: Config,
                    output_path: Path | None = None) -> Path:
    day_start, day_end = _day_bounds(report_date)

    # Read data
    if config.storage_backend == "cosmos":
        from pixel.storage.factory import create_database

        db = create_database(config)
        try:
            window_events = db.get_window_events(day_start, day_end)
            keyboard_stats = db.get_keyboard_stats(day_start, day_end)
            screenshots = db.get_screenshots(day_start, day_end)
            browser_visits = db.get_browser_visits(day_start, day_end)
        finally:
            db.close()
    else:
        db_path = config.db_path
        if not db_path.exists():
            raise FileNotFoundError(f"Database not found: {db_path}")

        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row

        window_events = conn.execute(
            "SELECT * FROM window_events WHERE started_at < ? AND (ended_at > ? OR ended_at IS NULL) "
            "ORDER BY started_at",
            (day_end, day_start),
        ).fetchall()
        window_events = [dict(r) for r in window_events]

        keyboard_stats = conn.execute(
            "SELECT * FROM keyboard_stats WHERE interval_start >= ? AND interval_start < ? "
            "ORDER BY interval_start",
            (day_start, day_end),
        ).fetchall()
        keyboard_stats = [dict(r) for r in keyboard_stats]

        screenshots = conn.execute(
            "SELECT * FROM screenshots WHERE captured_at >= ? AND captured_at < ? ORDER BY captured_at",
            (day_start, day_end),
        ).fetchall()
        screenshots = [dict(r) for r in screenshots]

        browser_visits = conn.execute(
            "SELECT * FROM browser_visits WHERE visited_at >= ? AND visited_at < ? ORDER BY visited_at",
            (day_start, day_end),
        ).fetchall()
        browser_visits = [dict(r) for r in browser_visits]

    # Aggregate window data
    app_totals: dict[str, float] = {}
    for e in window_events:
        dur = e.get("duration") or 0
        app = e.get("app_name", "unknown")
        app_totals[app] = app_totals.get(app, 0) + dur

    sorted_apps = sorted(app_totals.items(), key=lambda x: x[1], reverse=True)
    app_color = {app: PALETTE[i % len(PALETTE)] for i, (app, _) in enumerate(sorted_apps)}

    # Timeline: 96 x 15-min buckets
    timeline_buckets: list[dict] = []
    bucket_labels = [f"{h:02d}:{m:02d}" for h in range(24) for m in (0, 15, 30, 45)]
    top_apps = [a for a, _ in sorted_apps[:10]]

    app_bucket_data: dict[str, list[float]] = {app: [0.0] * 96 for app in top_apps}

    for e in window_events:
        app = e.get("app_name", "unknown")
        if app not in top_apps:
            continue
        es = max(e.get("started_at", 0), day_start)
        ee = min(e.get("ended_at") or time.time(), day_end)
        if ee <= es:
            continue
        # Distribute across buckets
        for bi in range(96):
            b_start = day_start + bi * 900
            b_end = b_start + 900
            overlap = min(ee, b_end) - max(es, b_start)
            if overlap > 0:
                app_bucket_data[app][bi] += overlap

    timeline_datasets = [
        {
            "label": app,
            "data": app_bucket_data[app],
            "backgroundColor": app_color.get(app, "#999"),
        }
        for app in top_apps
    ]

    # Keyboard hourly stats
    hourly_keys = [0] * 24
    hourly_clicks = [0] * 24
    total_keys = 0
    total_active_seconds = 0
    for ks in keyboard_stats:
        h = int((ks["interval_start"] - day_start) / 3600)
        if 0 <= h < 24:
            hourly_keys[h] += ks.get("key_count", 0)
            hourly_clicks[h] += ks.get("mouse_clicks", 0)
        total_keys += ks.get("key_count", 0)
        total_active_seconds += ks.get("active_seconds", 0)

    # Browser domains
    domain_counts: dict[str, int] = {}
    for v in browser_visits:
        d = v.get("domain", "")
        if d:
            domain_counts[d] = domain_counts.get(d, 0) + 1
    top_domains = sorted(domain_counts.items(), key=lambda x: x[1], reverse=True)[:20]

    # Summary stats
    total_tracked = sum(e.get("duration") or 0 for e in window_events)
    total_active_hours = total_active_seconds / 3600
    productivity = _compute_productivity_score(total_active_hours, total_keys, window_events)

    # Screenshot thumbnails — embed small ones as base64
    screenshot_items = []
    for s in screenshots:
        thumb = s.get("thumbnail_path")
        thumb_data = None
        if thumb and Path(thumb).exists():
            if Path(thumb).stat().st_size < 100 * 1024:
                with open(thumb, "rb") as f:
                    thumb_data = "data:image/jpeg;base64," + base64.b64encode(f.read()).decode()
            else:
                thumb_data = f"file://{thumb}"
        screenshot_items.append({
            "captured_at": s.get("captured_at", 0),
            "file_path": s.get("file_path", ""),
            "thumb_data": thumb_data,
            "time_str": datetime.datetime.fromtimestamp(s.get("captured_at", 0)).strftime("%H:%M:%S"),
        })

    chart_data = {
        "bucketLabels": bucket_labels,
        "timelineDatasets": timeline_datasets,
        "hourLabels": [f"{h:02d}:00" for h in range(24)],
        "hourlyKeys": hourly_keys,
        "hourlyClicks": hourly_clicks,
        "appLabels": [a for a, _ in sorted_apps[:15]],
        "appDurations": [round(d, 1) for _, d in sorted_apps[:15]],
        "appColors": [app_color.get(a, "#999") for a, _ in sorted_apps[:15]],
        "topDomains": [{"domain": d, "visits": c} for d, c in top_domains],
        "screenshots": screenshot_items,
        "summary": {
            "date": report_date.isoformat(),
            "trackedTime": _format_duration(total_tracked),
            "activeTime": _format_duration(total_active_seconds),
            "productivityScore": productivity,
            "appsUsed": len(app_totals),
            "sitesVisited": len(domain_counts),
            "totalKeys": total_keys,
        },
        "version": __version__,
        "generatedAt": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }

    # Render template
    from jinja2 import Environment, FileSystemLoader, select_autoescape
    templates_dir = Path(__file__).parent / "templates"
    env = Environment(
        loader=FileSystemLoader(str(templates_dir)),
        autoescape=select_autoescape(["html"]),
    )
    template = env.get_template("report.html")
    html = template.render(
        chart_data_json=json.dumps(chart_data),
        **chart_data,
    )

    if output_path is None:
        config.reports_dir.mkdir(parents=True, exist_ok=True)
        output_path = config.reports_dir / f"report_{report_date.isoformat()}.html"

    output_path.write_text(html, encoding="utf-8")
    log.info("Report written to %s", output_path)
    return output_path
