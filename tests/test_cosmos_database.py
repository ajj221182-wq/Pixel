import datetime
import time

from pixel.storage.cosmos_database import _days_between, _local_day
from pixel.storage.factory import create_database
from pixel.config import Config


def _ts(y, mo, d, h=0, mi=0, s=0):
    return time.mktime(datetime.datetime(y, mo, d, h, mi, s).timetuple())


def test_local_day():
    assert _local_day(_ts(2026, 8, 11, 10)) == "2026-08-11"


def test_days_between_single_day():
    start = _ts(2026, 8, 11, 0, 0, 0)
    end = _ts(2026, 8, 11, 23, 59, 59)
    assert _days_between(start, end) == ["2026-08-11"]


def test_days_between_includes_previous_day_when_requested():
    start = _ts(2026, 8, 11, 0, 0, 0)
    end = _ts(2026, 8, 11, 23, 59, 59)
    assert _days_between(start, end, include_prev=True) == ["2026-08-10", "2026-08-11"]


def test_days_between_spans_multiple_days():
    start = _ts(2026, 8, 11, 0, 0, 0)
    end = _ts(2026, 8, 13, 23, 59, 59)
    assert _days_between(start, end) == ["2026-08-11", "2026-08-12", "2026-08-13"]


def test_factory_requires_cosmos_credentials():
    cfg = Config()
    cfg.storage_backend = "cosmos"
    cfg.cosmos_endpoint = ""
    cfg.cosmos_key = ""
    try:
        create_database(cfg)
        assert False, "expected RuntimeError"
    except RuntimeError as e:
        assert "cosmos" in str(e).lower()


def test_factory_rejects_unknown_backend():
    cfg = Config()
    cfg.storage_backend = "postgres"
    try:
        create_database(cfg)
        assert False, "expected RuntimeError"
    except RuntimeError as e:
        assert "Unknown storage_backend" in str(e)
