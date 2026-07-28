from dataclasses import dataclass


@dataclass
class WindowEvent:
    session_id: int
    started_at: float
    ended_at: float | None
    app_name: str
    wm_class: str
    title: str


@dataclass
class KeyboardStat:
    session_id: int
    interval_start: float
    interval_end: float
    key_count: int
    mouse_clicks: int
    mouse_moves: int
    active_seconds: int


@dataclass
class ScreenshotRecord:
    session_id: int
    captured_at: float
    file_path: str
    thumbnail_path: str | None
    width: int
    height: int
    file_size: int


@dataclass
class BrowserVisit:
    session_id: int
    visited_at: float
    url: str
    domain: str
    title: str
    source: str
