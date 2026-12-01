"""Crossref API client. Owner: Person B.

Include mailto=CONTACT_EMAIL on every request, timeout 20 s, 2 retries,
cache everything in the DB. Never crash the app."""

from __future__ import annotations

import hashlib
import json
import time
from urllib.parse import quote

import httpx
import streamlit as st

BASE_URL = "https://api.crossref.org"
TIMEOUT_S = 20
MAX_RETRIES = 2
BACKOFF_S = 1.0


def _user_agent() -> str:
    """User-Agent including the app name and the contact email (polite pool)."""
    email = ""
    try:
        email = st.secrets.get("CONTACT_EMAIL", "")
    except Exception:
        pass
    return f"PCP-PhD-Research-Assistant/1.0 (mailto:{email})"


def _mailto() -> str:
    try:
        return st.secrets.get("CONTACT_EMAIL", "")
    except Exception:
        return ""


def _cache_key(url: str, params: dict) -> str:
    return hashlib.sha256(
        json.dumps([url, sorted(params.items())], sort_keys=True).encode()
    ).hexdigest()


def _request(path: str, params: dict | None = None) -> dict | None:
    """GET {BASE_URL}{path} with timeout, retries, mailto, caching.

    Returns the parsed "message" dict on success, None on 404 or error.
    core.cache is Person D's file: cache failures are ignored silently.
    """
    from core import cache as core_cache

    params = dict(params or {})
    mailto = _mailto()
    if mailto:
        params["mailto"] = mailto
    url = f"{BASE_URL}{path}"
    key = _cache_key(url, params)

    cached = core_cache.cache_get(key)  # never raises
    if cached:
        try:
            return json.loads(cached)
        except ValueError:
            pass  # damaged cache entry: treat as a miss and refetch

    headers = {"User-Agent": _user_agent()}
    for attempt in range(MAX_RETRIES + 1):
        try:
            resp = httpx.get(url, params=params, headers=headers, timeout=TIMEOUT_S)
            if resp.status_code == 404:
                return None
            resp.raise_for_status()
            message = resp.json().get("message", {})
            core_cache.cache_set(key, json.dumps(message))  # never raises
            return message
        except Exception:
            if attempt < MAX_RETRIES:
                time.sleep(BACKOFF_S * (2**attempt))
            continue

    # Never raise to the UI: log and return None.
    try:
        from core.events import log_event

        log_event("refs_api_error", {"api": "crossref", "path": path})
    except Exception:
        pass
    return None


def get_by_doi(doi: str) -> dict | None:
    """GET https://api.crossref.org/works/{doi}. None on 404 or error."""
    # DOIs may contain # ? ; and spaces: encode them so the path is not cut short.
    return _request(f"/works/{quote(doi.strip(), safe='/')}")


def search_bibliographic(query: str, rows: int = 3) -> list[dict]:
    """GET https://api.crossref.org/works?query.bibliographic={query}&rows={rows}."""
    message = _request("/works", params={"query.bibliographic": query, "rows": rows})
    items = (message or {}).get("items", [])
    return items if isinstance(items, list) else []


def to_simple(item: dict) -> dict:
    """Flatten a Crossref item into {title, year, doi, authors}.

    Crossref titles are lists; the year lives in issued.date-parts."""
    title_list = item.get("title") or []
    title = title_list[0] if isinstance(title_list, list) and title_list else None

    year = None
    date_parts = (item.get("issued") or {}).get("date-parts") or []
    if date_parts and date_parts[0]:
        year = date_parts[0][0]

    authors = [
        f"{a.get('given', '')} {a.get('family', '')}".strip()
        for a in item.get("author", []) or []
        if isinstance(a, dict)
    ]
    return {
        "title": title,
        "year": year,
        "doi": item.get("DOI"),
        "authors": authors,
        "url": item.get("URL"),
    }
