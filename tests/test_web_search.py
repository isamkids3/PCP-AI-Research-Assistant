"""Tests for features/web_search.py. Owner: Person C.

No real network calls: the Tavily client is replaced with a fake, and
core.cache / core.events / core.db are mocked (Person D's, may still be stubs).
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from features import web_search
from features.web_search import (
    WebSearchBudgetExceeded,
    tavily_search,
)
from features.web_search import (
    web_search as web_search_tool,
)

TAVILY_RESPONSE = {
    "results": [
        {
            "title": "Malaysian thesis portal",
            "url": "https://example.edu/thesis",
            "content": "A thesis about x.",
        },
        {
            "title": "Local journal",
            "url": "https://journal.example.my",
            "content": "An article about y.",
        },
    ]
}


class FakeTavilyClient:
    """Fake TavilyClient that counts calls and can be made to fail."""

    calls: list[str] = []
    responses: list[dict | Exception] = []

    def __init__(self, api_key: str | None = None):
        pass

    def search(self, query: str, **kwargs) -> dict:
        FakeTavilyClient.calls.append(query)
        reply = FakeTavilyClient.responses.pop(0)
        if isinstance(reply, Exception):
            raise reply
        assert kwargs.get("search_depth") == "basic"
        assert kwargs.get("include_answer") is False
        assert kwargs.get("include_raw_content") is False
        return reply


@pytest.fixture(autouse=True)
def fake_tavily():
    FakeTavilyClient.calls = []
    FakeTavilyClient.responses = [dict(TAVILY_RESPONSE)]
    with patch("tavily.TavilyClient", FakeTavilyClient):
        yield FakeTavilyClient


@pytest.fixture(autouse=True)
def no_cache():
    store: dict[str, str] = {}
    with (
        patch.object(web_search, "_cache_get", side_effect=lambda k: store.get(k)),
        patch.object(web_search, "_cache_set", side_effect=lambda k, v: store.__setitem__(k, v)),
    ):
        yield store


@pytest.fixture(autouse=True)
def no_events():
    with patch.object(web_search, "_log_event") as logged:
        yield logged


@pytest.fixture(autouse=True)
def budget():
    """Patch the event-count query; tests set state['count'] to control the cap."""
    state = {"count": 0}
    with patch.object(web_search, "_count_today_web_searches", side_effect=lambda: state["count"]):
        with patch.object(web_search, "_daily_cap", side_effect=lambda: 100):
            yield state


@pytest.fixture(autouse=True)
def no_sleep():
    with patch("time.sleep"):
        yield


def test_returns_web_results():
    results = tavily_search("rainbows in Malaysia")
    assert len(results) == 2
    assert results[0].title == "Malaysian thesis portal"
    assert results[0].url == "https://example.edu/thesis"


def test_cache_hit_makes_no_second_call():
    tavily_search("rainbows in Malaysia")
    tavily_search("rainbows in Malaysia")
    assert FakeTavilyClient.calls.count("rainbows in Malaysia") == 1


def test_query_is_logged_without_results(no_events):
    tavily_search("rainbows in Malaysia")
    logged = [c.args for c in no_events.call_args_list]
    assert ("web_search", {"query": "rainbows in Malaysia"}) in logged
    for _event_type, detail in logged:
        assert "results" not in str(detail)


def test_daily_cap_raises_when_reached(budget):
    budget["count"] = 100  # at the cap
    with pytest.raises(WebSearchBudgetExceeded):
        tavily_search("rainbows in Malaysia")
    assert FakeTavilyClient.calls == []  # no Tavily call was made


def test_daily_cap_below_threshold_passes(budget):
    budget["count"] = 99  # one below the cap
    results = tavily_search("rainbows in Malaysia")
    assert len(results) == 2


def test_retries_then_gives_up_softly(fake_tavily, no_events):
    fake_tavily.responses = [RuntimeError("boom"), RuntimeError("boom"), RuntimeError("boom")]
    results = tavily_search("rainbows in Malaysia")
    assert results == []
    assert len(fake_tavily.calls) == 3  # 1 try + 2 retries
    assert any(c.args[0] == "web_search_error" for c in no_events.call_args_list)


def test_retries_then_succeeds(fake_tavily):
    fake_tavily.responses = [RuntimeError("transient"), dict(TAVILY_RESPONSE)]
    results = tavily_search("rainbows in Malaysia")
    assert len(results) == 2


def test_tool_output_format():
    output = web_search_tool.invoke({"query": "rainbows in Malaysia"})
    lines = output.split("\n")
    assert lines[0] == "Malaysian thesis portal | https://example.edu/thesis | A thesis about x."
    assert lines[1] == "Local journal | https://journal.example.my | An article about y."


def test_tool_reports_budget_exceeded(budget):
    budget["count"] = 100
    output = web_search_tool.invoke({"query": "rainbows in Malaysia"})
    assert output == "web search limit reached"


def test_tool_handles_empty_results(fake_tavily):
    fake_tavily.responses = [{"results": []}]
    output = web_search_tool.invoke({"query": "obscure grey literature"})
    assert output == "no web results found"
