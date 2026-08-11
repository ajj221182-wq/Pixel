import logging
import math
import threading
import time

from pixel.storage import KeyboardStat
from pixel.storage.base import StorageBackend

log = logging.getLogger(__name__)


class KeyboardCollector:
    def __init__(self, config, db: StorageBackend, session_id: int):
        self._config = config
        self._db = db
        self._session_id = session_id
        self._lock = threading.Lock()
        self._reset_counters()
        self._kb_listener = None
        self._mouse_listener = None

    def _reset_counters(self):
        self._interval_start = time.time()
        self._key_count = 0
        self._mouse_clicks = 0
        self._mouse_moves = 0
        self._last_mouse_pos: tuple | None = None
        self._active_seconds: set[int] = set()

    def start(self):
        try:
            from pynput import keyboard, mouse

            self._kb_listener = keyboard.Listener(on_press=self._on_key)
            self._mouse_listener = mouse.Listener(
                on_click=self._on_click,
                on_move=self._on_move,
            )
            self._kb_listener.start()
            self._mouse_listener.start()
            log.info("Keyboard/mouse tracking started")
        except ImportError:
            log.warning("pynput not installed — keyboard/mouse tracking disabled")
        except Exception:
            log.exception("Failed to start keyboard/mouse listeners")

    def stop(self):
        if self._kb_listener:
            try:
                self._kb_listener.stop()
            except Exception:
                pass
        if self._mouse_listener:
            try:
                self._mouse_listener.stop()
            except Exception:
                pass

    def flush(self):
        now = time.time()
        with self._lock:
            stat = KeyboardStat(
                session_id=self._session_id,
                interval_start=self._interval_start,
                interval_end=now,
                key_count=self._key_count,
                mouse_clicks=self._mouse_clicks,
                mouse_moves=self._mouse_moves,
                active_seconds=len(self._active_seconds),
            )
            self._reset_counters()

        if stat.key_count > 0 or stat.mouse_clicks > 0 or stat.mouse_moves > 0:
            self._db.push(stat)

    def _mark_active(self):
        self._active_seconds.add(int(time.time()))

    def _on_key(self, key):
        with self._lock:
            self._key_count += 1
            self._mark_active()

    def _on_click(self, x, y, button, pressed):
        if pressed:
            with self._lock:
                self._mouse_clicks += 1
                self._mark_active()

    def _on_move(self, x, y):
        with self._lock:
            if self._last_mouse_pos is not None:
                dx = x - self._last_mouse_pos[0]
                dy = y - self._last_mouse_pos[1]
                self._mouse_moves += int(math.sqrt(dx * dx + dy * dy))
                self._mark_active()
            self._last_mouse_pos = (x, y)
