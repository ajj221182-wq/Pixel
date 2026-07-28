import tempfile
from pathlib import Path

from pixel.config import Config, load_config


def test_default_config():
    cfg = Config()
    assert cfg.window_poll_interval == 1.0
    assert cfg.screenshot_interval == 300.0
    assert cfg.eod_report_time == "23:00"
    assert "pixel" in str(cfg.db_path)


def test_derived_paths():
    cfg = Config()
    assert cfg.db_path == cfg.data_dir / "pixel.db"
    assert cfg.screenshots_dir == cfg.data_dir / "screenshots"
    assert cfg.reports_dir == cfg.data_dir / "reports"
    assert cfg.pid_path == cfg.data_dir / "pixel.pid"


def test_load_config_no_file():
    # Should not raise even without a toml file
    cfg = load_config()
    assert cfg is not None


def test_load_config_with_toml(tmp_path):
    import os
    os.environ["XDG_CONFIG_HOME"] = str(tmp_path)
    config_dir = tmp_path / "pixel"
    config_dir.mkdir()
    (config_dir / "pixel.toml").write_text(
        'window_poll_interval = 2.0\n'
        'log_level = "DEBUG"\n'
    )
    cfg = load_config()
    assert cfg.window_poll_interval == 2.0
    assert cfg.log_level == "DEBUG"
    # Restore
    del os.environ["XDG_CONFIG_HOME"]
