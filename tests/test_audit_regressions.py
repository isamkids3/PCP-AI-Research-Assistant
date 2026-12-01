"""Regression tests for the audit fixes in shared helpers (no network, no database)."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import httpx
import pytest

import core.db as db
import core.settings as settings
from core.text_utils import excel_safe, title_score

# --- core.text_utils ------------------------------------------------------------


@pytest.mark.parametrize(
    ("a", "b", "low", "high"),
    [
        ("Introduction", "Introduction to research methods in education", 0, 74.9),
        ("Climate change", "Climate change impacts on rice farming in Malaysia", 0, 74.9),
        (
            "The effects of rainfall on rice yields",
            "Effects of rainfall on the yields of rice",
            90,
            100,
        ),
        ("A Study of Rainbows", "a study of rainbows", 100, 100),
        ("", "Anything", 0, 0),
    ],
)
def test_title_score(a, b, low, high):
    assert low <= title_score(a, b) <= high


def test_excel_safe():
    assert excel_safe("=1+1") == "'=1+1"
    assert excel_safe("@SUM(A1)") == "'@SUM(A1)"
    assert excel_safe("-5 cmd") == "'-5 cmd"
    assert excel_safe("plain") == "plain"
    assert excel_safe(42) == 42


# --- core.settings --------------------------------------------------------------


class _SettingsTable:
    def __init__(self, store: dict, calls: list):
        self.store, self.calls, self.key = store, calls, None

    def select(self, *_a):
        return self

    def eq(self, _col, value):
        self.key = value
        return self

    def limit(self, _n):
        return self

    def upsert(self, row):
        self.store[row["key"]] = row["value"]
        return self

    def execute(self):
        self.calls.append(self.key)
        result = MagicMock()
        result.data = [{"value": self.store[self.key]}] if self.key in self.store else []
        return result


@pytest.fixture
def settings_db(monkeypatch):
    store: dict[str, str] = {"language": "BM"}
    calls: list = []
    fake = MagicMock()
    fake.table = lambda _name: _SettingsTable(store, calls)
    monkeypatch.setattr(settings, "get_client", lambda: fake)
    return store, calls


def test_settings_are_cached_and_writes_invalidate(settings_db):
    store, calls = settings_db
    assert settings.get_setting("language") == "BM"
    assert settings.get_setting("language") == "BM"
    assert calls == ["language"]  # second read served from the cache
    settings.set_setting("language", "EN")
    assert settings.get_setting("language") == "EN"  # the write invalidated the key


def test_missing_setting_cached_but_default_respected(settings_db):
    _store, calls = settings_db
    assert settings.get_setting("chapters", "x") == "x"
    assert settings.get_setting("chapters") is None
    assert calls == ["chapters"]


def test_output_language(settings_db):
    assert settings.output_language_code() == "BM"
    assert settings.output_language() == "Bahasa Melayu"


def test_settings_failure_is_not_cached(monkeypatch):
    assert settings.get_setting("language", "EN") == "EN"  # conftest: DB raises
    assert settings._cache == {}


# --- core.db --------------------------------------------------------------------


class _PagedQuery:
    def __init__(self, rows: list[dict], ranges: list):
        self.rows, self.ranges, self._range = rows, ranges, (0, 0)

    def select(self, *_a, **_k):
        return self

    def eq(self, *_a):
        return self

    def gte(self, *_a):
        return self

    def order(self, *_a, **_k):
        return self

    def range(self, start, end):
        self._range = (start, end)
        self.ranges.append(self._range)
        return self

    def execute(self):
        result = MagicMock()
        result.data = self.rows[self._range[0] : self._range[1] + 1]
        return result


def test_select_all_pages_past_the_row_cap(monkeypatch):
    rows = [{"id": i} for i in range(2500)]
    ranges: list = []
    fake = MagicMock()
    fake.table = lambda _name: _PagedQuery(rows, ranges)
    monkeypatch.setattr(db, "get_client", lambda: fake)
    assert len(db.select_all("events", "id")) == 2500
    assert ranges == [(0, 999), (1000, 1999), (2000, 2999)]


def test_update_rows_requires_a_filter():
    with pytest.raises(db.DBError):
        db.update_rows("feedback_items", {"done": True})


# --- core.llm -------------------------------------------------------------------


def test_json_retries_do_not_multiply_network_retries(monkeypatch):
    from pydantic import BaseModel

    from core import llm

    class Colour(BaseModel):
        name: str

    monkeypatch.setattr(llm, "_secrets", lambda: {"LLM_MODEL": "m"})
    monkeypatch.setattr(llm, "cache_get", lambda key: None)
    monkeypatch.setattr(llm, "cache_set", lambda key, value: None)
    monkeypatch.setattr(llm, "_backoff", lambda attempt: None)
    client = MagicMock()
    client.chat.completions.create.side_effect = RuntimeError("network down")
    with patch.object(llm, "_get_client", return_value=client):
        with pytest.raises(llm.LLMError):
            llm.chat_json([{"role": "user", "content": "hi"}], Colour)
    # First attempt: 1 call + 2 retries, then it gives up (no 3 x 3 = 9 calls).
    assert client.chat.completions.create.call_count == 3


# --- OpenAlex ---------------------------------------------------------------------


class _Response:
    def __init__(self, status: int = 200, body: str = "{}"):
        self.status_code, self._body = status, body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("e", request=None, response=None)

    def json(self):
        return json.loads(self._body)


@pytest.fixture
def openalex_env(monkeypatch):
    from features.apis import openalex

    requested: list[str] = []
    client = MagicMock()

    def get(url, params=None):
        requested.append(url)
        return client.next_response

    client.get = get
    client.next_response = _Response(body="<html>not json</html>")
    monkeypatch.setattr(openalex, "_get_client", lambda: client)
    monkeypatch.setattr(openalex, "_sleep", lambda: None)
    monkeypatch.setattr(openalex.time, "sleep", lambda s: None)
    monkeypatch.setattr(openalex, "_cache_get", lambda key: None)
    monkeypatch.setattr(openalex, "_cache_set", lambda key, value: None)
    monkeypatch.setattr(openalex, "_log_event", lambda *a: None)
    return openalex, client, requested


def test_openalex_non_json_returns_empty(openalex_env):
    openalex, _client, _requested = openalex_env
    assert openalex.search_works("x") == []


def test_openalex_bad_cache_is_a_miss(openalex_env, monkeypatch):
    openalex, client, _requested = openalex_env
    monkeypatch.setattr(openalex, "_cache_get", lambda key: "{broken")
    client.next_response = _Response(body='{"results": [{"id": "W1"}]}')
    assert openalex.search_works("x") == [{"id": "W1"}]


def test_openalex_get_work_encodes_doi_and_ids(openalex_env):
    openalex, client, requested = openalex_env
    client.next_response = _Response(body='{"id": "https://openalex.org/W5"}')
    openalex.get_work("10.1000/a#b?c")
    openalex.get_work("https://doi.org/10.1000/xyz")
    openalex.get_work("https://openalex.org/W5")
    assert requested[0].endswith("/works/doi:10.1000/a%23b%3Fc")
    assert requested[1].endswith("/works/doi:10.1000/xyz")
    assert requested[2].endswith("/works/W5")


def test_openalex_to_simple():
    from features.apis.openalex import to_simple

    simple = to_simple(
        {
            "id": "https://openalex.org/W1",
            "title": "T",
            "publication_year": 2021,
            "doi": "https://doi.org/10.9/Z",
            "authorships": [{"author": {"display_name": "Ana Lee"}}],
        }
    )
    assert simple == {
        "title": "T",
        "year": 2021,
        "doi": "10.9/Z",
        "authors": ["Ana Lee"],
        "url": "https://doi.org/10.9/Z",
    }


# --- web search budget ------------------------------------------------------------


def test_web_budget_fails_closed_when_count_unreadable(monkeypatch):
    from features import web_search

    monkeypatch.setattr(web_search, "_daily_cap", lambda: 7)
    # conftest makes core.db.get_client raise: the count must not read as 0.
    assert web_search._count_today_web_searches() == 7


def test_web_cache_hit_served_even_at_cap(monkeypatch):
    from features import web_search

    cached = json.dumps({"results": [{"title": "t", "url": "u", "content": "c"}]})
    monkeypatch.setattr(web_search, "_cache_get", lambda key: cached)
    monkeypatch.setattr(web_search, "_count_today_web_searches", lambda: 999)
    results = web_search.tavily_search("q")
    assert [r.title for r in results] == ["t"]
