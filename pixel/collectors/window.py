import logging
import os
import subprocess
import threading
import time
from typing import NamedTuple

from pixel.storage import WindowEvent
from pixel.storage.base import StorageBackend

log = logging.getLogger(__name__)


class WindowInfo(NamedTuple):
    app_name: str
    wm_class: str
    title: str
    pid: int | None


def _get_window_ewmh() -> WindowInfo | None:
    try:
        from Xlib import display as xdisplay
        from ewmh import EWMH

        ewmh = EWMH()
        win = ewmh.getActiveWindow()
        if win is None:
            return None

        wm_class = win.get_wm_class()
        wm_class_str = wm_class[1].lower() if wm_class else ""
        title = ewmh.getWmName(win) or ""
        if isinstance(title, bytes):
            title = title.decode("utf-8", errors="replace")

        # Try to get PID from _NET_WM_PID
        pid = ewmh.getWmPid(win)
        app_name = wm_class_str
        if pid:
            try:
                comm = Path(f"/proc/{pid}/comm").read_text().strip()
                app_name = comm
            except Exception:
                pass

        return WindowInfo(app_name=app_name or "unknown", wm_class=wm_class_str,
                          title=str(title)[:255], pid=pid)
    except Exception:
        return None


def _get_window_xdotool() -> WindowInfo | None:
    try:
        result = subprocess.run(
            ["xdotool", "getactivewindow", "getwindowname", "getwindowpid"],
            capture_output=True, text=True, timeout=1
        )
        if result.returncode != 0:
            return None
        lines = result.stdout.strip().splitlines()
        title = lines[0] if len(lines) > 0 else ""
        pid_str = lines[1] if len(lines) > 1 else ""
        pid = int(pid_str) if pid_str.isdigit() else None
        app_name = "unknown"
        if pid:
            try:
                from pathlib import Path
                app_name = Path(f"/proc/{pid}/comm").read_text().strip()
            except Exception:
                pass
        return WindowInfo(app_name=app_name, wm_class="", title=title[:255], pid=pid)
    except Exception:
        return None


# Import Path once at module level
from pathlib import Path


class WindowCollector:
    def __init__(self, config, db: StorageBackend, session_id: int):
        self._config = config
        self._db = db
        self._session_id = session_id
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="pixel-window", daemon=True)
        self._current_event_id: int | None = None
        self._current_info: WindowInfo | None = None

        # Detect best method
        self._method = self._detect_method()
        if self._method is None:
            log.warning("No display available — window tracking disabled (DISPLAY=%s)",
                        os.environ.get("DISPLAY", "unset"))

    def _detect_method(self):
        if not os.environ.get("DISPLAY"):
            return None
        try:
            from ewmh import EWMH
            EWMH()
            return "ewmh"
        except Exception:
            pass
        try:
            result = subprocess.run(["xdotool", "--version"], capture_output=True, timeout=1)
            if result.returncode == 0:
                return "xdotool"
        except Exception:
            pass
        return None

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._thread.join(timeout=3)

    def _poll_once(self) -> WindowInfo | None:
        if self._method == "ewmh":
            return _get_window_ewmh()
        if self._method == "xdotool":
            return _get_window_xdotool()
        return None

    def _loop(self):
        while not self._stop.is_set():
            try:
                info = self._poll_once()
                if info is not None:
                    self._handle(info)
            except Exception:
                log.exception("Window collector error")
            self._stop.wait(self._config.window_poll_interval)

        # Close the last open event on shutdown
        self._close_current()

    def _handle(self, info: WindowInfo):
        if info.app_name in self._config.excluded_apps:
            return

        # Detect change: compare app+title
        if self._current_info is not None:
            if (info.app_name == self._current_info.app_name and
                    info.title == self._current_info.title):
                return  # No change

        # Close previous event
        self._close_current()

        # Open new event
        now = time.time()
        event = WindowEvent(
            session_id=self._session_id,
            started_at=now,
            ended_at=None,
            app_name=info.app_name,
            wm_class=info.wm_class,
            title=info.title,
        )
        self._db.push(event)
        self._current_info = info
        # We need the row ID to close it later, but push is async.
        # Instead, we track by time and update all open events for this session.
        self._current_start = now

    def _close_current(self):
        if self._current_info is None:
            return
        now = time.time()
        # Close any open window_events for this session started at _current_start
        self._db.push(("close_open_windows", self._session_id, self._current_start, now))
        self._current_info = None
        self._current_start = None
