"""Tests for Task B2: Crossref client. Mocked httpx, no network.

core.cache and core.events are Person D's stubs — mocked with unittest.mock.patch."""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import pytest
import streamlit as st

import features.apis.crossref as crossref

FIXTURES = Path(__file__).parent / "fixtures" / "b"


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _mock_response(status_code: int, json_data: dict | None = None) -> MagicMock:
    resp = MagicMock(spec=httpx.Response)
    resp.status_code = status_code
    if json_data is not None:
        resp.json.return_value = json_data
    if status_code >= 400:
        resp.raise_for_status.side_effect = httpx.HTTPStatusError(
            "error", request=MagicMock(), response=resp
        )
    else:
        resp.raise_for_status.return_value = None
    return resp


@pytest.fixture(autouse=True)
def _no_cache_no_events():
    """Mock Person D's cache and events stubs, and provide CONTACT_EMAIL."""
    fake_secrets = {"CONTACT_EMAIL": "team@example.com"}
    with (
        patch("core.cache.cache_get", return_value=None),
        patch("core.cache.cache_set", return_value=None),
        patch("core.events.log_event", return_value=None),
        patch.object(st, "secrets", fake_secrets, create=True),
    ):
        yield


@patch("httpx.get")
def test_get_by_doi_found(mock_get):
    fixture = load_fixture("doi_found.json")
    mock_get.return_value = _mock_response(200, fixture)
    result = crossref.get_by_doi("10.1234/example.2020")
    assert result == fixture["message"]
    # mailto + polite User-Agent on the request
    _, kwargs = mock_get.call_args
    assert kwargs["params"]["mailto"]


@patch("httpx.get")
def test_get_by_doi_404(mock_get):
    mock_get.return_value = _mock_response(404, {"status": "failed"})
    assert crossref.get_by_doi("10.9999/nope") is None


@patch("time.sleep")
@patch("httpx.get")
def test_get_by_doi_error_returns_none_not_raise(mock_get, _sleep):
    mock_get.side_effect = httpx.ConnectError("network down")
    assert crossref.get_by_doi("10.1234/x") is None


@patch("httpx.get")
def test_search_bibliographic_returns_items(mock_get):
    fixture = load_fixture("search_items.json")
    mock_get.return_value = _mock_response(200, fixture)
    items = crossref.search_bibliographic("kajian motivasi pelajar", rows=2)
    assert len(items) == 2
    _, kwargs = mock_get.call_args
    assert kwargs["params"]["query.bibliographic"] == "kajian motivasi pelajar"
    assert kwargs["params"]["rows"] == 2


@patch("httpx.get")
def test_search_error_returns_empty_list(mock_get):
    mock_get.side_effect = httpx.ConnectError("network down")
    assert crossref.search_bibliographic("anything") == []


@patch("core.cache.cache_get", return_value=json.dumps({"already": "cached"}))
def test_cache_hit_skips_http(_cache_get):
    assert crossref.get_by_doi("10.1234/cached") == {"already": "cached"}


def test_to_simple_from_fixture():
    item = load_fixture("doi_found.json")["message"]
    simple = crossref.to_simple(item)
    assert simple["title"] == "Deep Learning for Bahasa Melayu Sentiment Analysis"
    assert simple["year"] == 2020
    assert simple["doi"] == "10.1234/example.2020"
    assert simple["authors"] == ["Aisyah Mohd Noor", "Wei Lun Tan"]


def test_to_simple_missing_year():
    item = {"DOI": "10.1/x", "title": ["No year work"], "author": []}
    simple = crossref.to_simple(item)
    assert simple["year"] is None
    assert simple["authors"] == []
