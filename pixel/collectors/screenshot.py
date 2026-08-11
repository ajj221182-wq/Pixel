import logging
import os
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

from pixel.storage import ScreenshotRecord
from pixel.storage.base import StorageBackend

log = logging.getLogger(__name__)

_GB = 1024 ** 3


def _dir_size(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


class ScreenshotCollector:
    def __init__(self, config, db: StorageBackend, session_id: int):
        self._config = config
        self._db = db
        self._session_id = session_id
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="pixel-screenshot", daemon=True)

    def start(self):
        if not os.environ.get("DISPLAY"):
            log.warning("No DISPLAY — screenshot capture disabled")
            return
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._thread.join(timeout=5)

    def _loop(self):
        # Capture once shortly after start, then on interval
        self._stop.wait(5)
        while not self._stop.is_set():
            try:
                self._capture()
            except Exception:
                log.exception("Screenshot capture error")
            self._stop.wait(self._config.screenshot_interval)

    def _capture(self) -> ScreenshotRecord | None:
        screenshots_dir = self._config.screenshots_dir

        # Storage guard
        if screenshots_dir.exists():
            used_gb = _dir_size(screenshots_dir) / _GB
            if used_gb > self._config.screenshot_max_total_gb:
                log.warning("Screenshot storage exceeds %.1fGB limit — skipping", self._config.screenshot_max_total_gb)
                return None

        now = datetime.now()
        date_dir = screenshots_dir / now.strftime("%Y-%m-%d")
        date_dir.mkdir(parents=True, exist_ok=True)
        ts = now.strftime("%H-%M-%S")
        filepath = date_dir / f"screenshot_{ts}.jpg"
        thumb_path = date_dir / f"thumb_{ts}.jpg"

        img = self._grab_screen()
        if img is None:
            return None

        try:
            from PIL import Image

            # Resize if too wide
            if img.width > self._config.screenshot_max_width:
                ratio = self._config.screenshot_max_width / img.width
                img = img.resize(
                    (self._config.screenshot_max_width, int(img.height * ratio)),
                    Image.LANCZOS,
                )

            img.save(str(filepath), "JPEG", quality=self._config.screenshot_quality, optimize=True)

            # Thumbnail
            thumb = img.copy()
            thumb_ratio = self._config.thumbnail_width / img.width
            thumb = thumb.resize(
                (self._config.thumbnail_width, int(img.height * thumb_ratio)),
                Image.LANCZOS,
            )
            thumb.save(str(thumb_path), "JPEG", quality=70, optimize=True)

            file_size = filepath.stat().st_size
            record = ScreenshotRecord(
                session_id=self._session_id,
                captured_at=time.time(),
                file_path=str(filepath),
                thumbnail_path=str(thumb_path),
                width=img.width,
                height=img.height,
                file_size=file_size,
            )
            self._db.push(record)
            log.debug("Screenshot saved: %s", filepath)
            return record
        except Exception:
            log.exception("Failed to save screenshot")
            return None

    def _grab_screen(self):
        # Method 1: mss
        try:
            import mss
            from PIL import Image
            with mss.mss() as sct:
                monitor = sct.monitors[0]
                raw = sct.grab(monitor)
                return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
        except ImportError:
            pass
        except Exception:
            log.debug("mss capture failed, trying fallback")

        # Method 2: scrot subprocess
        try:
            import tempfile
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
                tmp_path = tmp.name
            result = subprocess.run(["scrot", "-z", tmp_path], capture_output=True, timeout=5)
            if result.returncode == 0:
                from PIL import Image
                img = Image.open(tmp_path).convert("RGB")
                Path(tmp_path).unlink(missing_ok=True)
                return img
        except Exception:
            pass

        # Method 3: Xlib raw
        try:
            from Xlib import display as xdisplay, X
            from PIL import Image
            disp = xdisplay.Display()
            root = disp.screen().root
            geo = root.get_geometry()
            raw = root.get_image(0, 0, geo.width, geo.height, X.ZPixmap, 0xFFFFFFFF)
            img = Image.frombytes("RGB", (geo.width, geo.height), raw.data, "raw", "BGRX")
            return img
        except Exception:
            log.warning("All screenshot methods failed")
            return None
