from pathlib import Path

import pytest

from pixel.support.knowledge_base import KnowledgeBase


@pytest.fixture
def kb(tmp_path):
    kb = KnowledgeBase(tmp_path / "support.db")
    yield kb
    kb.close()


def test_add_returns_incrementing_ids(kb):
    first = kb.add("checkout API 500s", "restarted the payment worker pool")
    second = kb.add("db connection pool exhausted", "raised max_connections")
    assert first == 1
    assert second == 2


def test_search_finds_matching_incident(kb):
    kb.add("checkout API returning 500 errors", "restarted the payment worker pool")
    kb.add("login page slow to load", "added an index on users.email")

    results = kb.search("checkout API throwing 500s again")
    assert len(results) == 1
    assert "checkout" in results[0]["issue"]


def test_search_no_match_returns_empty(kb):
    kb.add("checkout API returning 500 errors", "restarted the payment worker pool")
    results = kb.search("completely unrelated zzz qqq")
    assert results == []


def test_search_empty_query_returns_empty(kb):
    kb.add("checkout API returning 500 errors", "restarted the payment worker pool")
    assert kb.search("") == []


def test_list_recent_orders_newest_first(kb):
    kb.add("first incident", "fix one")
    kb.add("second incident", "fix two")
    rows = kb.list_recent()
    assert rows[0]["issue"] == "second incident"
    assert rows[1]["issue"] == "first incident"


def test_list_recent_respects_limit(kb):
    for i in range(5):
        kb.add(f"incident {i}", "fix")
    assert len(kb.list_recent(limit=2)) == 2
