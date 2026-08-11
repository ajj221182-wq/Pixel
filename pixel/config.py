import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path


def _xdg(env_var: str, default: str) -> Path:
    return Path(os.environ.get(env_var, default)).expanduser()


@dataclass
class Config:
    # Directories
    data_dir: Path = field(default_factory=lambda: _xdg("XDG_DATA_HOME", "~/.local/share") / "pixel")
    config_dir: Path = field(default_factory=lambda: _xdg("XDG_CONFIG_HOME", "~/.config") / "pixel")

    # Derived paths (set in __post_init__)
    db_path: Path = field(init=False)
    screenshots_dir: Path = field(init=False)
    reports_dir: Path = field(init=False)
    log_path: Path = field(init=False)
    pid_path: Path = field(init=False)

    # Collector intervals (seconds)
    window_poll_interval: float = 1.0
    keyboard_flush_interval: float = 60.0
    screenshot_interval: float = 300.0
    browser_poll_interval: float = 300.0

    # Screenshot settings
    screenshot_quality: int = 85
    screenshot_max_width: int = 1920
    thumbnail_width: int = 320
    screenshot_max_total_gb: float = 5.0

    # Report settings
    eod_report_time: str = "23:00"
    report_auto_open: bool = False

    # Browser sources to check
    browser_sources: list = field(default_factory=lambda: ["firefox", "chrome", "chromium"])

    # Apps to exclude from tracking
    excluded_apps: list = field(default_factory=list)

    # Logging
    log_level: str = "INFO"

    # Storage backend: "sqlite" (default, local file) or "cosmos" (Azure Cosmos DB, NoSQL API)
    storage_backend: str = "sqlite"
    cosmos_endpoint: str = ""
    cosmos_key: str = ""  # prefer the PIXEL_COSMOS_KEY env var over storing this in pixel.toml
    cosmos_database_name: str = "pixel"

    def __post_init__(self):
        self.db_path = self.data_dir / "pixel.db"
        self.screenshots_dir = self.data_dir / "screenshots"
        self.reports_dir = self.data_dir / "reports"
        self.log_path = self.data_dir / "pixel.log"
        self.pid_path = self.data_dir / "pixel.pid"


def load_config() -> Config:
    cfg = Config()
    toml_path = cfg.config_dir / "pixel.toml"
    if not toml_path.exists():
        return cfg

    with open(toml_path, "rb") as f:
        overrides = tomllib.load(f)

    for key, value in overrides.items():
        if hasattr(cfg, key):
            # Convert string paths back to Path objects
            if key in ("data_dir", "config_dir"):
                value = Path(value).expanduser()
            setattr(cfg, key, value)

    # Re-derive paths if data_dir was overridden
    cfg.__post_init__()
    return cfg
