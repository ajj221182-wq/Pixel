import logging
import queue
import threading
import time
import uuid
from datetime import datetime, timedelta

from azure.cosmos import CosmosClient, PartitionKey, exceptions

from pixel import __version__
from pixel.storage import BrowserVisit, KeyboardStat, ScreenshotRecord, WindowEvent

log = logging.getLogger(__name__)

_SENTINEL = object()

# Containers share the database's provisioned throughput, which keeps a
# single account comfortably within the Cosmos DB free tier (1000 RU/s,
# 25 GB storage). Every container is partitioned by "/day" (a local
# YYYY-MM-DD string) because every read pixel performs is a single-day
# lookup — this makes reports a single- or two-partition query instead of
# a full cross-partition scan.
_CONTAINERS = {
    "sessions": "/day",
    "window_events": "/day",
    "keyboard_stats": "/day",
    "screenshots": "/day",
    "browser_visits": "/day",
}

_DEFAULT_THROUGHPUT = 400


def _local_day(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d")


def _days_between(day_start: float, day_end: float, include_prev: bool = False) -> list[str]:
    start_day = datetime.fromtimestamp(day_start).date()
    end_day = datetime.fromtimestamp(max(day_end - 1, day_start)).date()
    if include_prev:
        start_day -= timedelta(days=1)
    days = []
    d = start_day
    while d <= end_day:
        days.append(d.isoformat())
        d += timedelta(days=1)
    return days


class CosmosDatabase:
    """Storage backend that persists Pixel activity data to Azure Cosmos DB (NoSQL API)."""

    def __init__(self, endpoint: str, key: str, database_name: str = "pixel"):
        self._client = CosmosClient(endpoint, credential=key)
        self._db = self._client.create_database_if_not_exists(
            id=database_name, offer_throughput=_DEFAULT_THROUGHPUT
        )
        self._containers = {
            name: self._db.create_container_if_not_exists(
                id=name, partition_key=PartitionKey(path=pk)
            )
            for name, pk in _CONTAINERS.items()
        }
        self._session_days: dict[int, str] = {}
        self._queue: queue.SimpleQueue = queue.SimpleQueue()
        self._writer_thread = threading.Thread(
            target=self._writer_loop, name="pixel-cosmos-writer", daemon=True
        )
        self._writer_thread.start()

    # ── Session lifecycle (synchronous, like the SQLite backend) ────────────

    def start_session(self, pid: int) -> int:
        return self.import_session(time.time(), None, pid, __version__)

    def import_session(self, started_at: float, ended_at: float | None, pid: int, version: str) -> int:
        """Create a session document with explicit timestamps (used by start_session
        and by the sqlite->cosmos migration script to preserve original session ids)."""
        session_id = int(started_at * 1_000_000)
        day = _local_day(started_at)
        self._containers["sessions"].upsert_item({
            "id": str(session_id),
            "session_id": session_id,
            "day": day,
            "started_at": started_at,
            "ended_at": ended_at,
            "pid": pid,
            "version": version,
        })
        self._session_days[session_id] = day
        return session_id

    def end_session(self, session_id: int):
        container = self._containers["sessions"]
        day = self._session_days.get(session_id)
        try:
            if day is not None:
                item = container.read_item(item=str(session_id), partition_key=day)
            else:
                results = list(container.query_items(
                    query="SELECT * FROM c WHERE c.session_id = @sid",
                    parameters=[{"name": "@sid", "value": session_id}],
                    enable_cross_partition_query=True,
                ))
                item = results[0] if results else None
            if item is None:
                log.warning("end_session: session %s not found", session_id)
                return
            item["ended_at"] = time.time()
            container.upsert_item(item)
        except exceptions.CosmosResourceNotFoundError:
            log.warning("end_session: session %s not found", session_id)

    # ── Async writes (queued, flushed by a background thread) ───────────────

    def close_window_event(self, event_id: str, ended_at: float):
        self._queue.put(("close_window", event_id, ended_at))

    def push(self, event):
        self._queue.put(event)

    def flush(self):
        self._queue.put(("flush_sync", object()))
        deadline = time.time() + 5.0
        while time.time() < deadline:
            time.sleep(0.05)
            if self._queue.empty():
                break

    def close(self):
        self.flush()
        self._queue.put(_SENTINEL)
        self._writer_thread.join(timeout=5)

    def _writer_loop(self):
        while True:
            items = []
            try:
                item = self._queue.get(timeout=2.0)
            except queue.Empty:
                continue

            if item is _SENTINEL:
                break

            items.append(item)
            while True:
                try:
                    nxt = self._queue.get_nowait()
                    if nxt is _SENTINEL:
                        self._flush_items(items)
                        return
                    items.append(nxt)
                except queue.Empty:
                    break

            self._flush_items(items)

    def _flush_items(self, items):
        for item in items:
            try:
                if isinstance(item, WindowEvent):
                    self._containers["window_events"].create_item({
                        "id": uuid.uuid4().hex,
                        "session_id": item.session_id,
                        "day": _local_day(item.started_at),
                        "started_at": item.started_at,
                        "ended_at": item.ended_at,
                        "app_name": item.app_name,
                        "wm_class": item.wm_class,
                        "title": item.title,
                    })
                elif isinstance(item, KeyboardStat):
                    self._containers["keyboard_stats"].create_item({
                        "id": uuid.uuid4().hex,
                        "session_id": item.session_id,
                        "day": _local_day(item.interval_start),
                        "interval_start": item.interval_start,
                        "interval_end": item.interval_end,
                        "key_count": item.key_count,
                        "mouse_clicks": item.mouse_clicks,
                        "mouse_moves": item.mouse_moves,
                        "active_seconds": item.active_seconds,
                    })
                elif isinstance(item, ScreenshotRecord):
                    self._containers["screenshots"].create_item({
                        "id": uuid.uuid4().hex,
                        "session_id": item.session_id,
                        "day": _local_day(item.captured_at),
                        "captured_at": item.captured_at,
                        "file_path": item.file_path,
                        "thumbnail_path": item.thumbnail_path,
                        "width": item.width,
                        "height": item.height,
                        "file_size": item.file_size,
                    })
                elif isinstance(item, BrowserVisit):
                    # Deterministic id from the unique (visited_at, url) pair gives us
                    # the same "insert or ignore" dedup the SQLite schema enforces.
                    dedup_id = uuid.uuid5(uuid.NAMESPACE_URL, f"{item.visited_at}:{item.url}").hex
                    try:
                        self._containers["browser_visits"].create_item({
                            "id": dedup_id,
                            "session_id": item.session_id,
                            "day": _local_day(item.visited_at),
                            "visited_at": item.visited_at,
                            "url": item.url,
                            "domain": item.domain,
                            "title": item.title,
                            "source": item.source,
                        })
                    except exceptions.CosmosResourceExistsError:
                        pass
                elif isinstance(item, tuple) and item[0] == "close_window":
                    self._close_window_by_id(item[1], item[2])
                elif isinstance(item, tuple) and item[0] == "close_open_windows":
                    self._close_open_windows(item[1], item[2], item[3])
                elif isinstance(item, tuple) and item[0] == "flush_sync":
                    pass  # marker consumed; continue
            except Exception:
                log.exception("Cosmos DB writer error")

    def _close_window_by_id(self, event_id, ended_at: float):
        container = self._containers["window_events"]
        results = list(container.query_items(
            query="SELECT * FROM c WHERE c.id = @id",
            parameters=[{"name": "@id", "value": str(event_id)}],
            enable_cross_partition_query=True,
        ))
        if not results:
            return
        item = results[0]
        item["ended_at"] = ended_at
        container.upsert_item(item)

    def _close_open_windows(self, session_id: int, started_at: float, ended_at: float):
        container = self._containers["window_events"]
        day = _local_day(started_at)
        query = (
            "SELECT * FROM c WHERE c.session_id = @sid AND c.started_at = @started "
            "AND (NOT IS_DEFINED(c.ended_at) OR c.ended_at = null)"
        )
        params = [
            {"name": "@sid", "value": session_id},
            {"name": "@started", "value": started_at},
        ]
        items = list(container.query_items(query=query, parameters=params, partition_key=day))
        for it in items:
            it["ended_at"] = ended_at
            container.upsert_item(it)

    # ── Reads ─────────────────────────────────────────────────────────────

    def get_window_events(self, day_start: float, day_end: float) -> list[dict]:
        return self._query_open_ended("window_events", "started_at", "ended_at", day_start, day_end)

    def get_sessions(self, day_start: float, day_end: float) -> list[dict]:
        return self._query_open_ended("sessions", "started_at", "ended_at", day_start, day_end)

    def get_keyboard_stats(self, day_start: float, day_end: float) -> list[dict]:
        return self._query_half_open("keyboard_stats", "interval_start", day_start, day_end)

    def get_screenshots(self, day_start: float, day_end: float) -> list[dict]:
        return self._query_half_open("screenshots", "captured_at", day_start, day_end)

    def get_browser_visits(self, day_start: float, day_end: float) -> list[dict]:
        return self._query_half_open("browser_visits", "visited_at", day_start, day_end)

    def get_last_event_time(self) -> float | None:
        container = self._containers["window_events"]
        results = list(container.query_items(
            query="SELECT VALUE MAX(c.started_at) FROM c",
            enable_cross_partition_query=True,
        ))
        return results[0] if results and results[0] is not None else None

    def _query_open_ended(self, container_name: str, start_field: str, end_field: str,
                           day_start: float, day_end: float) -> list[dict]:
        container = self._containers[container_name]
        query = (
            f"SELECT * FROM c WHERE c.{start_field} < @day_end "
            f"AND (c.{end_field} > @day_start OR NOT IS_DEFINED(c.{end_field}) OR c.{end_field} = null)"
        )
        params = [
            {"name": "@day_end", "value": day_end},
            {"name": "@day_start", "value": day_start},
        ]
        results = []
        # Events open/spanning from the previous calendar day are stored in
        # yesterday's partition, so it's included alongside today's.
        for day in _days_between(day_start, day_end, include_prev=True):
            results.extend(container.query_items(query=query, parameters=params, partition_key=day))
        results.sort(key=lambda r: r[start_field])
        return results

    def _query_half_open(self, container_name: str, field: str,
                          day_start: float, day_end: float) -> list[dict]:
        container = self._containers[container_name]
        query = f"SELECT * FROM c WHERE c.{field} >= @start AND c.{field} < @end"
        params = [{"name": "@start", "value": day_start}, {"name": "@end", "value": day_end}]
        results = []
        for day in _days_between(day_start, day_end, include_prev=False):
            results.extend(container.query_items(query=query, parameters=params, partition_key=day))
        results.sort(key=lambda r: r[field])
        return results
