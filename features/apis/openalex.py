"""OpenAlex API client. Owner: Person C.

Respect OpenAlex politely: mailto=CONTACT_EMAIL on every request, send
OPENALEX_API_KEY as api_key param if present in secrets, sleep 0.2 s between
calls, timeout 20 s, 2 retries, cache everything. Never crash the app: every
public function returns None or [] instead of raising (errors are logged as
'openalex_error' events). Tests replace _get_client() and _cache_* with mocks;
no real network happens in tests.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from urllib.parse import quote

import httpx

BASE_URL = "https://api.openalex.org"
BATCH_SIZE = 50  # max openalex_id values per /works?filter=openalex_id:... call
_TIMEOUT = 20.0
_RETRIES = 2
_SLEEP_BETWEEN_CALLS = 0.2


def _secrets() -> dict:
    """Read the OpenAlex-relevant secrets, tolerating a missing st.secrets (tests)."""
    try:
        import streamlit as st

        return dict(st.secrets)
    except Exception:
        return {}


def _mailto() -> str | None:
    """CONTACT_EMAIL for the OpenAlex polite pool."""
    return _secrets().get("CONTACT_EMAIL") or None


def _api_key() -> str | None:
    """OPENALEX_API_KEY if present in secrets, else None."""
    return _secrets().get("OPENALEX_API_KEY") or None


def _cache_get(key: str) -> str | None:
    """Cache lookup through core.cache (never raises)."""
    from core import cache

    return cache.cache_get(key)


def _cache_set(key: str, value: str) -> None:
    """Cache write through core.cache (never raises)."""
    from core import cache

    cache.cache_set(key, value)


def _log_event(event_type: str, detail: dict) -> None:
    """Log through core.events. Never raise."""
    from core import events

    try:
        events.log_event(event_type, detail)
    except Exception:
        pass


def _cache_key(method: str, url: str, params: dict) -> str:
    """sha256 of the full URL with params."""
    query = "&".join(f"{k}={v}" for k, v in sorted(params.items()))
    return hashlib.sha256(f"{method} {url} {query}".encode()).hexdigest()


_shared_client: httpx.Client | None = None


def _get_client() -> httpx.Client:
    """One shared httpx client, reused across calls so connections (and TLS
    handshakes) are pooled. httpx.Client is thread-safe. Tests monkeypatch this."""
    global _shared_client
    if _shared_client is None or _shared_client.is_closed:
        _shared_client = httpx.Client(timeout=_TIMEOUT)
    return _shared_client


def _sleep() -> None:
    """Polite pause between OpenAlex calls (0.2 s)."""
    time.sleep(_SLEEP_BETWEEN_CALLS)


def _request(path: str, params: dict | None = None) -> dict | None:
    """GET {BASE_URL}{path} with polite params, cache, retries and 0.2 s pacing.

    Returns the parsed JSON dict, or None on any failure (never raises).
    Retries up to 2 times with backoff on 5xx / network errors; 404 returns None
    immediately; non-JSON or malformed responses are logged and return None.
    """
    params = dict(params or {})
    if _mailto():
        params["mailto"] = _mailto()
    if _api_key():
        params["api_key"] = _api_key()

    key = _cache_key("GET", BASE_URL + path, params)
    cached = _cache_get(key)
    if cached is not None:
        try:
            data = json.loads(cached)
            if isinstance(data, dict):
                return data
        except ValueError:
            pass  # damaged cache entry: treat as a miss and refetch

    last_error = "unknown"
    for attempt in range(_RETRIES + 1):
        try:
            _sleep()
            response = _get_client().get(BASE_URL + path, params=params)
            if response.status_code == 404:
                return None
            response.raise_for_status()
            data = response.json()
            if isinstance(data, dict):
                _cache_set(key, json.dumps(data))
                return data
            last_error = "non-dict JSON response"
        except (httpx.HTTPError, ValueError) as exc:  # ValueError: non-JSON body
            last_error = f"{type(exc).__name__}: {exc}"
        if attempt < _RETRIES:
            time.sleep(0.5 * (2**attempt))
    _log_event("openalex_error", {"path": path, "error": last_error})
    return None


def get_work(doi_or_id: str) -> dict | None:
    """GET https://api.openalex.org/works/doi:{doi} (or /works/{openalex_id})."""
    identifier = doi_or_id.strip()
    if identifier.lower().startswith("https://openalex.org/"):
        identifier = identifier.rsplit("/", 1)[-1]
    if re.fullmatch(r"[wW]\d+", identifier):  # an OpenAlex id like W123
        path = f"/works/{identifier.upper()}"
    else:  # a DOI (bare or as a doi.org URL); encode characters like # ? ; in the path
        doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", identifier, flags=re.IGNORECASE)
        path = f"/works/doi:{quote(doi, safe='/')}"
    data = _request(path)
    if not data or "id" not in data:
        return None
    return data


def search_works(query: str, per_page: int = 3) -> list[dict]:
    """GET /works?search={query}&per-page={per_page}."""
    data = _request("/works", {"search": query, "per-page": per_page})
    return list(data.get("results", [])) if data else []


def search_by_author_year(surname: str, year: int) -> list[dict]:
    """Search by author surname with a publication_year filter."""
    data = _request(
        "/works",
        {"search": surname, "filter": f"publication_year:{year}", "per-page": 10},
    )
    return list(data.get("results", [])) if data else []


def get_referenced_works(openalex_id: str) -> list[dict]:
    """Backward snowballing: referenced_works of a work, batch-fetched up to 50/call."""
    work = get_work(openalex_id)
    if not work:
        return []
    ids = [ref_id.rsplit("/", 1)[-1] for ref_id in work.get("referenced_works", [])]
    works: list[dict] = []
    for start in range(0, len(ids), BATCH_SIZE):
        batch = ids[start : start + BATCH_SIZE]
        filter_value = "|".join(batch)
        data = _request("/works", {"filter": f"openalex_id:{filter_value}", "per-page": BATCH_SIZE})
        if data:
            works.extend(data.get("results", []))
    return works


def get_citing_works(openalex_id: str, limit: int = 25) -> list[dict]:
    """Forward snowballing: works citing this one, most-cited first."""
    identifier = openalex_id.strip()
    if identifier.lower().startswith("10."):
        work = get_work(identifier)
        if not work:
            return []
        identifier = work["id"].rsplit("/", 1)[-1]
    data = _request(
        "/works",
        {
            "filter": f"cites:{identifier}",
            "sort": "cited_by_count:desc",
            "per-page": limit,
        },
    )
    return list(data.get("results", [])) if data else []


def to_simple(work: dict) -> dict:
    """Flatten an OpenAlex work into {title, year, doi, authors, url} — the same
    shape as crossref.to_simple, so the reference checker can score either."""
    doi = work.get("doi") or None
    if doi:
        doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi, flags=re.IGNORECASE)
    authors = [
        (authorship.get("author") or {}).get("display_name") or ""
        for authorship in work.get("authorships") or []
        if isinstance(authorship, dict)
    ]
    return {
        "title": work.get("title") or work.get("display_name"),
        "year": work.get("publication_year"),
        "doi": doi,
        "authors": [a for a in authors if a],
        "url": work.get("doi") or work.get("id"),
    }


def rebuild_abstract(inverted_index: dict | None) -> str | None:
    """Rebuild abstract text from abstract_inverted_index (word -> [positions])."""
    if not inverted_index:
        return None
    positions: dict[int, str] = {}
    length = 0
    for word, slots in inverted_index.items():
        for slot in slots:
            if not isinstance(slot, int) or slot < 0:
                continue
            positions[slot] = word
            length = max(length, slot + 1)
    if not positions:
        return None
    return " ".join(positions.get(i, "") for i in range(length)).strip() or None
