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
        self.calls: list[Any] = []

    def select(self, *_args):
        return self

    def insert(self, row):
        self.calls.append(("insert", row))
        return self

    def upsert(self, row, on_conflict=None):
        self.calls.append(("upsert", row, on_conflict))
        return self

    def eq(self, *_args, **_kwargs):
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, _n):
        return self

    def gte(self, *_args, **_kwargs):
        return self

    def execute(self) -> FakeResult:
        if self.error:
            raise self.error
        if self.calls and not self.data:
            last = self.calls[-1]
            rows = last[1]
            if isinstance(rows, list):
                return FakeResult([{**row, "id": "uuid-1"} for row in rows])
            return FakeResult([{**rows, "id": "uuid-1"}])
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

    from tests.conftest import REAL_GET_CLIENT

    monkeypatch.setattr(db.st, "secrets", EmptySecrets(), raising=False)
    REAL_GET_CLIENT.clear()
    with pytest.raises(DBError, match="SUPABASE_URL"):
        REAL_GET_CLIENT()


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


# --- db.insert_pages ---------------------------------------------------------


def test_insert_pages_batches_of_50(client):
    set_table(client, "pages", FakeQuery())
    pages = {i: f"text {i}" for i in range(1, 121)}  # 120 pages
    db.insert_pages("u1", pages)
    q = get_table(client, "pages")
    batches = [rows for kind, rows in q.calls if kind == "insert"]
    assert len(batches) == 3  # 50 + 50 + 20
    assert len(batches[-1]) == 20
    assert batches[-1][0]["page_no"] == 101
    assert batches[-1][0]["paper_id"] == "u1"


def test_insert_pages_single_batch(client):
    set_table(client, "pages", FakeQuery())
    db.insert_pages("u1", {1: "a", 2: "b"})
    q = get_table(client, "pages")
    assert len(q.calls) == 1
    assert [row["page_no"] for row in q.calls[0][1]] == [1, 2]


def test_insert_pages_failure_raises_dberror(client):
    set_table(client, "pages", FakeQuery(error=RuntimeError("boom")))
    with pytest.raises(DBError, match="insert pages"):
        db.insert_pages("u1", {1: "a"})


# --- db.upsert_rows / db.select_rows ----------------------------------------


def test_upsert_rows_without_conflict(client):
    set_table(client, "matrix_cells", FakeQuery())
    db.upsert_rows("matrix_cells", [{"paper_id": "u1", "field": "aim"}])
    kind, rows, on_conflict = get_table(client, "matrix_cells").calls[-1]
    assert kind == "upsert"
    assert rows == [{"paper_id": "u1", "field": "aim"}]
    assert on_conflict is None


def test_upsert_rows_with_conflict(client):
    set_table(client, "settings", FakeQuery())
    db.upsert_rows("settings", [{"key": "language", "value": "BM"}], on_conflict="key")
    kind, _rows, on_conflict = get_table(client, "settings").calls[-1]
    assert kind == "upsert"
    assert on_conflict == "key"


def test_upsert_rows_failure_raises_dberror(client):
    set_table(client, "settings", FakeQuery(error=RuntimeError("boom")))
    with pytest.raises(DBError, match="upsert rows"):
        db.upsert_rows("settings", [{"key": "k", "value": "v"}])


def test_select_rows_with_filters(client):
    set_table(client, "papers", FakeQuery([{"id": "u1", "status": "active"}]))
    assert db.select_rows("papers", status="active") == [{"id": "u1", "status": "active"}]


def test_select_rows_columns(client):
    set_table(client, "papers", FakeQuery([{"title": "A"}]))
    assert db.select_rows("papers", columns="title") == [{"title": "A"}]


def test_select_rows_failure_raises_dberror(client):
    set_table(client, "papers", FakeQuery(error=RuntimeError("boom")))
    with pytest.raises(DBError, match="select rows"):
        db.select_rows("papers")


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
    _kind, rows, _oc = get_table(client, "cache").calls[-1]
    assert {k: rows[k] for k in ("key", "value")} == {"key": "k", "value": "v"}
    assert "created_at" in rows  # refreshed on every write so expiry works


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
    kind, rows = get_table(client, "events").calls[-1]
    assert kind == "insert"
    assert rows["event_type"] == "matrix_extracted"
    assert rows["detail"] == {"paper_id": "u1", "verified": 4}  # a dict for the jsonb column


def test_log_event_failure_is_silent(client, capsys):
    set_table(client, "events", FakeQuery(error=RuntimeError("boom")))
    events.log_event("x", {})  # must not raise
    assert "log_event" in capsys.readouterr().err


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
    _kind, rows, _oc = get_table(client, "settings").calls[-1]
    assert rows == {"key": "language", "value": "BM"}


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
