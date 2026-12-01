"""Tests for core/db.py, core/cache.py, core/events.py, core/settings.py [D].

All Supabase access is mocked — no network calls (SPEC Section 12).
"""

from __future__ import annotations

from typing import Any

import pytest

import core.cache as cache
import core.db as db
import core.events as events
import core.settings as settings
from core.db import DBError

SECRETS = {"SUPABASE_URL": "https://example.supabase.co", "SUPABASE_KEY": "anon-key"}


class FakeResult:
    def __init__(self, data: list[dict[str, Any]]):
        self.data = data


class FakeQuery:
    """Chainable stand-in for the supabase query builder."""

    def __init__(self, data: list[dict[str, Any]] | None = None, error: Exception | None = None):
        self.data = data if data is not None else []
        self.error = error

    def select(self, *_args):
        return self

    def insert(self, row):
        self.inserted = row
        return self

    def upsert(self, row):
        self.inserted = row
        return self

    def eq(self, *_args, **_kwargs):
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, _n):
        return self

    def execute(self) -> FakeResult:
        if self.error:
            raise self.error
        if hasattr(self, "inserted") and not self.data:
            return FakeResult([{**self.inserted, "id": "uuid-1"}])
        return FakeResult(self.data)


@pytest.fixture
def client(monkeypatch):
    """Patch st.secrets and get_client in each module to use a fake client."""
    fake = type("FakeClient", (), {})()
    fake.tables: dict[str, FakeQuery] = {}

    def table(name: str) -> FakeQuery:
        return fake.tables[name]

    fake.table = table
    monkeypatch.setattr(db.st, "secrets", SECRETS, raising=False)
    monkeypatch.setattr(db, "get_client", lambda: fake)
    monkeypatch.setattr(cache, "get_client", lambda: fake)
    monkeypatch.setattr(events, "get_client", lambda: fake)
    monkeypatch.setattr(settings, "get_client", lambda: fake)
    return fake


def set_table(fake: Any, name: str, query: FakeQuery) -> None:
    fake.tables = {name: query}


def get_table(fake: Any, name: str) -> FakeQuery:
    return fake.tables[name]


# --- db.get_client -----------------------------------------------------------


def test_get_client_missing_secrets(monkeypatch):
    class EmptySecrets(dict):
        def __getitem__(self, key):
            raise KeyError(key)

    monkeypatch.setattr(db.st, "secrets", EmptySecrets(), raising=False)
    monkeypatch.setattr(db, "_client", None)
    with pytest.raises(DBError, match="SUPABASE_URL"):
        db.get_client()


# --- db.list_papers ----------------------------------------------------------


def test_list_papers_returns_rows(client):
    set_table(client, "papers", FakeQuery([{"id": "u1", "title": "A", "status": "active"}]))
    assert [p["id"] for p in db.list_papers()] == ["u1"]


def test_list_papers_with_status_filter(client):
    set_table(client, "papers", FakeQuery([]))
    db.list_papers(status="suggested")  # exercises the eq() branch


def test_list_papers_db_failure_raises_dberror(client):
    set_table(client, "papers", FakeQuery(error=RuntimeError("boom")))
    with pytest.raises(DBError, match="list papers"):
        db.list_papers()


# --- db.insert_paper ---------------------------------------------------------


def test_insert_paper_returns_id(client):
    set_table(client, "papers", FakeQuery())
    assert db.insert_paper({"title": "T", "source": "uploaded"}) == "uuid-1"


# --- db.get_pages ------------------------------------------------------------


def test_get_pages_maps_page_numbers(client):
    set_table(
        client,
        "pages",
        FakeQuery([{"page_no": 1, "text": "a"}, {"page_no": 2, "text": "b"}]),
    )
    assert db.get_pages("u1") == {1: "a", 2: "b"}


def test_get_pages_null_text_becomes_empty(client):
    set_table(client, "pages", FakeQuery([{"page_no": 1, "text": None}]))
    assert db.get_pages("u1") == {1: ""}


# --- cache -------------------------------------------------------------------


def test_cache_get_miss_returns_none(client):
    set_table(client, "cache", FakeQuery([]))
    assert cache.cache_get("k") is None


def test_cache_get_hit(client):
    set_table(client, "cache", FakeQuery([{"value": "v"}]))
    assert cache.cache_get("k") == "v"


def test_cache_get_failure_returns_none(client):
    set_table(client, "cache", FakeQuery(error=RuntimeError("boom")))
    assert cache.cache_get("k") is None


def test_cache_set_upserts(client):
    set_table(client, "cache", FakeQuery())
    cache.cache_set("k", "v")
    assert get_table(client, "cache").inserted == {"key": "k", "value": "v"}


def test_cache_set_failure_is_silent(client):
    set_table(client, "cache", FakeQuery(error=RuntimeError("boom")))
    cache.cache_set("k", "v")  # must not raise


def test_cache_json_roundtrip(client):
    set_table(client, "cache", FakeQuery([{"value": '{"a": 1}'}]))
    assert cache.cache_get_json("k") == {"a": 1}


def test_cache_json_bad_value_returns_none(client):
    set_table(client, "cache", FakeQuery([{"value": "not json"}]))
    assert cache.cache_get_json("k") is None


# --- events ------------------------------------------------------------------


def test_log_event_inserts_row(client):
    set_table(client, "events", FakeQuery())
    events.log_event("matrix_extracted", {"paper_id": "u1", "verified": 4})
    inserted = get_table(client, "events").inserted
    assert inserted["event_type"] == "matrix_extracted"
    assert '"paper_id"' in inserted["detail"]


def test_log_event_failure_is_silent(client):
    set_table(client, "events", FakeQuery(error=RuntimeError("boom")))
    events.log_event("x", {})  # must not raise


# --- settings ----------------------------------------------------------------


def test_get_setting_hit(client):
    set_table(client, "settings", FakeQuery([{"value": "BM"}]))
    assert settings.get_setting("language") == "BM"


def test_get_setting_miss_returns_default(client):
    set_table(client, "settings", FakeQuery([]))
    assert settings.get_setting("language", "EN") == "EN"
    assert settings.get_setting("language") is None


def test_get_setting_failure_returns_default(client):
    set_table(client, "settings", FakeQuery(error=RuntimeError("boom")))
    assert settings.get_setting("language", "EN") == "EN"


def test_set_setting_upserts(client):
    set_table(client, "settings", FakeQuery())
    settings.set_setting("language", "BM")
    assert get_table(client, "settings").inserted == {"key": "language", "value": "BM"}


def test_set_setting_failure_raises(client):
    set_table(client, "settings", FakeQuery(error=RuntimeError("boom")))
    with pytest.raises(Exception):
        settings.set_setting("language", "BM")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("true", True), ("TRUE", True), ("1", True), ("false", False), ("nope", False)],
)
def test_flag_parses_boolean_strings(client, raw, expected):
    set_table(client, "settings", FakeQuery([{"value": raw}]))
    assert settings.flag("tab_settings") is expected


def test_flag_missing_key_uses_default(client):
    set_table(client, "settings", FakeQuery([]))
    assert settings.flag("tab_settings") is False
    assert settings.flag("tab_settings", default=True) is True


def test_flag_db_failure_uses_default(client):
    set_table(client, "settings", FakeQuery(error=RuntimeError("boom")))
    assert settings.flag("tab_settings") is False
