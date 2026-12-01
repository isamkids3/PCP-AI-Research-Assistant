"""Tests for features/apis/openalex.py. Owner: Person C.

No real network calls: httpx.Client is monkeypatched with a fake that serves
canned JSON, and core.cache / core.events are mocked (they are Person D's and
may still be stubs).
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

from features.apis import openalex

FIXTURES = Path(__file__).parent / "fixtures" / "c"

WORK_1 = {
    "id": "https://openalex.org/W1",
    "doi": "https://doi.org/10.1234/abc",
    "title": "A study of rainbows",
    "publication_year": 2020,
    "referenced_works": [
        "https://openalex.org/W2",
        "https://openalex.org/W3",
    ],
}

WORK_2 = {"id": "https://openalex.org/W2", "title": "Ref one", "publication_year": 2018}
WORK_3 = {"id": "https://openalex.org/W3", "title": "Ref two", "publication_year": 2019}


class FakeResponse:
    def __init__(self, status_code: int, payload: dict | None):
        self.status_code = status_code
        self._payload = payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("error", request=None, response=None)

    def json(self) -> dict:
        assert self._payload is not None
        return self._payload


class FakeClient:
    """Fake httpx.Client: routes requests to canned responses and counts calls."""

    calls: list[str] = []

    def __init__(self, routes: dict[str, dict | None], statuses: dict[str, int] | None = None):
        self.routes = routes
        self.statuses = statuses or {}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def get(self, url: str, params: dict | None = None) -> FakeResponse:
        FakeClient.calls.append(url)
        path = url.replace(openalex.BASE_URL, "")
        for route_path, payload in self.routes.items():
            if path == route_path:
                status = self.statuses.get(route_path, 200)
                if status == 404:
                    return FakeResponse(404, None)
                return FakeResponse(status, payload)
        return FakeResponse(404, None)


@pytest.fixture(autouse=True)
def no_sleep():
    with patch.object(openalex, "_sleep"), patch.object(openalex.time, "sleep"):
        yield


@pytest.fixture(autouse=True)
def no_cache():
    """In-memory cache so cache-hit tests work without Person D's core.cache."""
    store: dict[str, str] = {}
    with (
        patch.object(openalex, "_cache_get", side_effect=lambda k: store.get(k)),
        patch.object(openalex, "_cache_set", side_effect=lambda k, v: store.__setitem__(k, v)),
    ):
        yield store


@pytest.fixture(autouse=True)
def no_events():
    with patch.object(openalex, "_log_event") as logged:
        yield logged


@pytest.fixture(autouse=True)
def no_secrets():
    with patch.object(openalex, "_secrets", return_value={}):
        yield


def patch_client(routes: dict[str, dict | None], statuses: dict[str, int] | None = None):
    client = FakeClient(routes, statuses)
    return patch.object(openalex, "_get_client", return_value=client)


def test_rebuild_abstract():
    """Words are placed at their positions; gaps are tolerated."""
    inverted = {"Rainbows": [0], "are": [1], "colourful": [3]}
    assert openalex.rebuild_abstract(inverted) == "Rainbows are  colourful"


def test_rebuild_abstract_none_cases():
    assert openalex.rebuild_abstract(None) is None
    assert openalex.rebuild_abstract({}) is None


def test_get_work_by_doi():
    with patch_client({"/works/doi:10.1234/abc": WORK_1}):
        assert openalex.get_work("10.1234/abc") == WORK_1


def test_get_work_404_returns_none():
    with patch_client({"/works/doi:10.9999/xxx": {}}, statuses={"/works/doi:10.9999/xxx": 404}):
        assert openalex.get_work("10.9999/xxx") is None


def test_search_works():
    routes = {"/works": {"results": [WORK_1, WORK_2], "meta": {"count": 2}}}
    with patch_client(routes):
        results = openalex.search_works("rainbows", per_page=2)
    assert results == [WORK_1, WORK_2]


def test_search_by_author_year():
    routes = {"/works": {"results": [WORK_1]}}
    with patch_client(routes):
        results = openalex.search_by_author_year("Smith", 2020)
    assert results == [WORK_1]


def test_get_referenced_works_batches():
    """120 referenced ids split into 3 batch calls (50 + 50 + 20)."""
    referenced = [f"https://openalex.org/W{i}" for i in range(100, 220)]
    seed = dict(WORK_1, referenced_works=referenced)
    batch_results = {"results": [WORK_2]}
    routes = {"/works": batch_results, "/works/doi:10.1234/abc": seed}
    FakeClient.calls.clear()
    with patch_client(routes):
        works = openalex.get_referenced_works("10.1234/abc")
    batch_calls = [c for c in FakeClient.calls if c.endswith("/works")]
    assert len(batch_calls) == 3
    assert len(works) == 3  # one canned result per batch call


def test_get_citing_works():
    routes = {"/works": {"results": [WORK_2, WORK_3]}}
    with patch_client(routes):
        results = openalex.get_citing_works("W1", limit=25)
    assert results == [WORK_2, WORK_3]


def test_cache_hit_makes_no_second_call():
    routes = {"/works": {"results": [WORK_1]}}
    FakeClient.calls.clear()
    with patch_client(routes):
        openalex.search_works("rainbows")
        openalex.search_works("rainbows")
    batch_calls = [c for c in FakeClient.calls if c.endswith("/works")]
    assert len(batch_calls) == 1


def test_error_returns_empty_and_logs(no_events):
    """5xx on both attempts -> [] and an openalex_error event logged."""
    routes = {"/works": {"results": []}}
    with patch_client(routes, statuses={"/works": 503}):
        results = openalex.search_works("rainbows")
    assert results == []
    assert no_events.called
    event_type, detail = no_events.call_args[0]
    assert event_type == "openalex_error"
    assert detail["path"] == "/works"


def test_mailto_and_api_key_params():
    """Polite pool + api_key are attached when secrets exist."""
    seen: list[tuple[str, dict]] = []

    class CapturingClient(FakeClient):
        def get(self, url: str, params: dict | None = None) -> FakeResponse:
            seen.append((url, params or {}))
            return super().get(url, params)

    routes = {"/works": {"results": [WORK_1]}}
    capturing = CapturingClient(routes)
    with patch.object(openalex, "_get_client", return_value=capturing):
        with patch.object(
            openalex, "_secrets", return_value={"CONTACT_EMAIL": "a@b.c", "OPENALEX_API_KEY": "k"}
        ):
            openalex.search_works("rainbows")
    assert seen and seen[0][1].get("mailto") == "a@b.c" and seen[0][1].get("api_key") == "k"


def test_fixture_files_load():
    """The saved OpenAlex JSON fixtures parse and their abstracts rebuild."""
    for name in ("work_minimal.json", "work_with_refs.json"):
        path = FIXTURES / name
        assert path.exists(), f"missing fixture {path}"
        data = json.loads(path.read_text(encoding="utf-8"))
        assert isinstance(data, dict)
        if data.get("abstract_inverted_index"):
            assert openalex.rebuild_abstract(data["abstract_inverted_index"])
