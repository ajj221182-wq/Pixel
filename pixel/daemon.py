import logging
import logging.handlers
import os
import signal
import sys
import threading
import time
from datetime import datetime, date
from pathlib import Path

from pixel import __version__
from pixel.config import Config
from pixel.collectors.browser import BrowserCollector
from pixel.collectors.keyboard import KeyboardCollector
from pixel.collectors.screenshot import ScreenshotCollector
from pixel.collectors.window import WindowCollector
from pixel.storage.base import StorageBackend
from pixel.storage.factory import create_database

log = logging.getLogger(__name__)


def _setup_logging(config: Config, foreground: bool = False):
    config.data_dir.mkdir(parents=True, exist_ok=True)
    level = getattr(logging, config.log_level.upper(), logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)-8s %(name)s: %(message)s")

    handlers: list[logging.Handler] = [
        logging.handlers.RotatingFileHandler(
            config.log_path, maxBytes=10 * 1024 * 1024, backupCount=3
        )
    ]
    if foreground:
        handlers.append(logging.StreamHandler(sys.stdout))

    root = logging.getLogger()
    root.setLevel(level)
    for h in handlers:
        h.setFormatter(fmt)
        root.addHandler(h)


def _write_pid(pid_path: Path):
    pid_path.parent.mkdir(parents=True, exist_ok=True)
    pid_path.write_text(str(os.getpid()))


def _read_pid(pid_path: Path) -> int | None:
    try:
        return int(pid_path.read_text().strip())
    except (FileNotFoundError, ValueError):
        return None


def _is_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, PermissionError):
        return False


def _next_eod_seconds(eod_time: str) -> float:
    """Return seconds until next occurrence of HH:MM today or tomorrow."""
    h, m = (int(x) for x in eod_time.split(":"))
    now = datetime.now()
    target = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if target <= now:
        target = target.replace(day=target.day + 1)
    return (target - now).total_seconds()


class Daemon:
    def __init__(self, config: Config):
        self._config = config
        self._stop = threading.Event()
        self._db: StorageBackend | None = None
        self._session_id: int | None = None

    # ── Public control methods ────────────────────────────────────────────

    def start(self, foreground: bool = False):
        pid = _read_pid(self._config.pid_path)
        if pid and _is_running(pid):
            print(f"Pixel is already running (PID {pid})")
            sys.exit(1)

        if foreground:
            _setup_logging(self._config, foreground=True)
            log.info("Starting Pixel %s in foreground", __version__)
            self._run()
        else:
            self._daemonize()

    def stop(self, timeout: int = 10):
        pid = _read_pid(self._config.pid_path)
        if pid is None or not _is_running(pid):
            print("Pixel is not running")
            sys.exit(1)

        os.kill(pid, signal.SIGTERM)
        deadline = time.time() + timeout
        while time.time() < deadline:
            if not _is_running(pid):
                print("Pixel stopped.")
                return
            time.sleep(0.25)

        # Force kill
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        print("Pixel force-killed.")

    def status(self) -> bool:
        pid = _read_pid(self._config.pid_path)
        if pid is None or not _is_running(pid):
            print("Pixel is not running")
            return False

        last_event = "unknown"
        if self._config.storage_backend != "sqlite" or self._config.db_path.exists():
            try:
                db = create_database(self._config)
                ts = db.get_last_event_time()
                db.close()
                if ts:
                    ago = int(time.time() - ts)
                    last_event = f"{ago}s ago"
            except Exception:
                pass

        print(f"Pixel is running (PID {pid})")
        print(f"Last event recorded: {last_event}")
        return True

    # ── Internal lifecycle ────────────────────────────────────────────────

    def _daemonize(self):
        # Double-fork daemonization
        try:
            if os.fork() > 0:
                sys.exit(0)  # parent exits
        except OSError as e:
            print(f"Fork #1 failed: {e}")
            sys.exit(1)

        os.setsid()

        try:
            if os.fork() > 0:
                sys.exit(0)  # session leader exits
        except OSError as e:
            print(f"Fork #2 failed: {e}")
            sys.exit(1)

        # Grandchild: redirect stdio
        sys.stdout.flush()
        sys.stderr.flush()
        with open(os.devnull) as f:
            os.dup2(f.fileno(), sys.stdin.fileno())
        with open(os.devnull, "w") as f:
            os.dup2(f.fileno(), sys.stdout.fileno())
            os.dup2(f.fileno(), sys.stderr.fileno())

        _setup_logging(self._config, foreground=False)
        log.info("Pixel %s daemon started (PID %d)", __version__, os.getpid())
        self._run()

    def _run(self):
        # Ensure directories exist
        for d in (self._config.data_dir, self._config.screenshots_dir, self._config.reports_dir):
            d.mkdir(parents=True, exist_ok=True)

        self._db = create_database(self._config)
        self._session_id = self._db.start_session(os.getpid())
        _write_pid(self._config.pid_path)

        # Instantiate collectors
        window = WindowCollector(self._config, self._db, self._session_id)
        keyboard = KeyboardCollector(self._config, self._db, self._session_id)
        screenshot = ScreenshotCollector(self._config, self._db, self._session_id)
        browser = BrowserCollector(self._config, self._db, self._session_id)

        # Signal handlers
        def _shutdown(signum, frame):
            log.info("Received signal %d — shutting down", signum)
            self._stop.set()

        signal.signal(signal.SIGTERM, _shutdown)
        signal.signal(signal.SIGINT, _shutdown)

        # Start collectors
        window.start()
        keyboard.start()
        screenshot.start()
        browser.start()

        log.info("All collectors started. Session ID: %d", self._session_id)

        # Main loop
        next_kbd_flush = time.time() + self._config.keyboard_flush_interval
        next_eod = time.time() + _next_eod_seconds(self._config.eod_report_time)

        while not self._stop.is_set():
            now = time.time()

            if now >= next_kbd_flush:
                keyboard.flush()
                next_kbd_flush = now + self._config.keyboard_flush_interval

            if now >= next_eod:
                try:
                    from pixel.reports.generator import generate_report
                    report_path = generate_report(date.today(), self._config)
                    log.info("EOD report generated: %s", report_path)
                except Exception:
                    log.exception("EOD report generation failed")
                next_eod = now + _next_eod_seconds(self._config.eod_report_time)

            self._stop.wait(timeout=5)

        # Graceful shutdown
        log.info("Stopping collectors...")
        window.stop()
        screenshot.stop()
        browser.stop()
        keyboard.flush()
        keyboard.stop()

        self._db.end_session(self._session_id)
        self._db.flush()
        self._db.close()

        try:
            self._config.pid_path.unlink(missing_ok=True)
        except Exception:
            pass

        log.info("Pixel stopped cleanly.")
