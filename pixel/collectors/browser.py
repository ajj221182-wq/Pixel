import glob
import logging
import shutil
import sqlite3
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlparse
import re

from pixel.storage import BrowserVisit
from pixel.storage.base import StorageBackend

log = logging.getLogger(__name__)

BROWSER_PATHS = {
    "firefox": ["~/.mozilla/firefox/*/places.sqlite"],
    "chrome": [
        "~/.config/google-chrome/Default/History",
        "~/.config/google-chrome/Profile */History",
    ],
    "chromium": [
        "~/.config/chromium/Default/History",
        "~/.config/chromium/Profile */History",
    ],
    "brave": [
        "~/.config/BraveSoftware/Brave-Browser/Default/History",
    ],
}

_CHROME_EPOCH_OFFSET = 11644473600  # seconds between 1601-01-01 and 1970-01-01


def _extract_domain(url: str) -> str:
    try:
        netloc = urlparse(url).netloc
        return re.sub(r"^www\.", "", netloc)
    except Exception:
        return ""


class BrowserCollector:
    def __init__(self, config, db: StorageBackend, session_id: int):
        self._config = config
        self._db = db
        self._session_id = session_id
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="pixel-browser", daemon=True)
        # Track the last seen timestamp per profile path
        self._last_seen: dict[str, float] = {}

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._thread.join(timeout=5)

    def _loop(self):
        while not self._stop.is_set():
            try:
                self._poll_all()
            except Exception:
                log.exception("Browser collector error")
            self._stop.wait(self._config.browser_poll_interval)

    def _poll_all(self):
        for source, patterns in BROWSER_PATHS.items():
            if source not in self._config.browser_sources:
                continue
            for pattern in patterns:
                expanded = glob.glob(str(Path(pattern).expanduser()))
                for db_path in expanded:
                    try:
                        visits = self._poll_profile(source, db_path)
                        for v in visits:
                            self._db.push(v)
                    except Exception:
                        log.debug("Failed to read browser history from %s", db_path)

    def _poll_profile(self, source: str, db_path: str) -> list[BrowserVisit]:
        last = self._last_seen.get(db_path, 0.0)

        # Copy DB to avoid lock conflicts with live browser
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            tmp_path = tmp.name
        try:
            shutil.copy2(db_path, tmp_path)
        except OSError:
            return []

        visits = []
        try:
            conn = sqlite3.connect(f"file:{tmp_path}?mode=ro", uri=True)
            conn.row_factory = sqlite3.Row

            if source == "firefox":
                visits = self._read_firefox(conn, last, source)
            else:
                visits = self._read_chromium(conn, last, source)

            conn.close()
        except Exception:
            log.debug("Error reading %s history", source)
        finally:
            Path(tmp_path).unlink(missing_ok=True)

        if visits:
            self._last_seen[db_path] = max(v.visited_at for v in visits) + 0.000001

        return visits

    def _read_firefox(self, conn, last_unix: float, source: str) -> list[BrowserVisit]:
        last_us = int(last_unix * 1_000_000)
        rows = conn.execute(
            "SELECT mhv.visit_date / 1000000.0 AS visited_at, mp.url, mp.title "
            "FROM moz_historyvisits mhv "
            "JOIN moz_places mp ON mhv.place_id = mp.id "
            "WHERE mhv.visit_date > ? "
            "ORDER BY mhv.visit_date ASC LIMIT 500",
            (last_us,),
        ).fetchall()

        return [
            BrowserVisit(
                session_id=self._session_id,
                visited_at=r["visited_at"],
                url=r["url"] or "",
                domain=_extract_domain(r["url"] or ""),
                title=r["title"] or "",
                source=source,
            )
            for r in rows
            if r["url"]
        ]

    def _read_chromium(self, conn, last_unix: float, source: str) -> list[BrowserVisit]:
        # Chrome timestamps: microseconds since 1601-01-01
        last_chrome = int((last_unix + _CHROME_EPOCH_OFFSET) * 1_000_000)
        rows = conn.execute(
            "SELECT last_visit_time / 1000000.0 - ? AS visited_at, url, title "
            "FROM urls WHERE last_visit_time > ? "
            "ORDER BY last_visit_time ASC LIMIT 500",
            (_CHROME_EPOCH_OFFSET, last_chrome),
        ).fetchall()

        return [
            BrowserVisit(
                session_id=self._session_id,
                visited_at=r["visited_at"],
                url=r["url"] or "",
                domain=_extract_domain(r["url"] or ""),
                title=r["title"] or "",
                source=source,
            )
            for r in rows
            if r["url"]
        ]
