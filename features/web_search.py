"""Web search via Tavily (Section 10b). Owner: Person C.

We wrap the SDK ourselves (not the ready-made LangChain Tavily tool) to control
caching, the daily budget and logging. basic search only (1 credit).
Privacy rule: only short queries go to Tavily — never thesis text or PDF content."""

from __future__ import annotations

import hashlib
import json
from datetime import date

from langchain_core.tools import tool

from core.schemas import WebResult


class WebSearchBudgetExceeded(Exception):
    """Raised when today's web_search event count >= WEB_SEARCH_DAILY_CAP."""


def _secrets() -> dict:
    """Read secrets, tolerating a missing st.secrets (tests)."""
    try:
        import streamlit as st

        return dict(st.secrets)
    except Exception:
        return {}


def _daily_cap() -> int:
    """WEB_SEARCH_DAILY_CAP from secrets (default 100)."""
    try:
        return int(_secrets().get("WEB_SEARCH_DAILY_CAP", 100))
    except (TypeError, ValueError):
        return 100


def _cache_key(query: str) -> str:
    """Cache key = sha256(query)."""
    return hashlib.sha256(query.encode()).hexdigest()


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


def _count_today_web_searches() -> int:
    """Count of today's 'web_search' events, read via core.db's client.

    The events table is our usage ledger. If it cannot be read, the cap is treated
    as reached (fail closed): a database outage must not mean unlimited paid searches.
    """
    from core import db

    try:
        client = db.get_client()
        today_iso = date.today().isoformat()
        response = (
            client.table("events")
            .select("id", count="exact")
            .eq("event_type", "web_search")
            .gte("created_at", today_iso)
            .execute()
        )
        return response.count or 0
    except Exception:  # noqa: BLE001
        return _daily_cap()


def _run_tavily_query(query: str, max_results: int) -> dict:
    """Call the Tavily client once. Isolated so tests can patch the client."""
    from tavily import TavilyClient

    client = TavilyClient(api_key=_secrets().get("TAVILY_API_KEY"))
    return client.search(
        query=query,
        search_depth="basic",
        max_results=max_results,
        include_answer=False,
        include_raw_content=False,
        timeout=20,
    )


def _parse_results(response: dict) -> list[WebResult]:
    """Turn a Tavily search response into WebResult models."""
    results = []
    for item in response.get("results", []):
        results.append(
            WebResult(
                title=item.get("title", ""),
                url=item.get("url", ""),
                content=item.get("content", ""),
            )
        )
    return results


def tavily_search(query: str, max_results: int = 5) -> list[WebResult]:
    """Search the web via Tavily (basic depth, 1 credit).

    - Cache by sha256(query) in the cache table (repeat queries cost nothing and
      are served even when the daily cap is reached).
    - Then check today's web_search event count; raise WebSearchBudgetExceeded
      if >= WEB_SEARCH_DAILY_CAP (or if the count cannot be read).
    - Log event 'web_search' with the query (NOT the results).
    - Timeout 20 s, 2 retries with backoff; on other failures return [] (never
      crash the app) and log 'web_search_error'.
    """
    key = _cache_key(query)
    cached = _cache_get(key)
    if cached is not None:
        try:
            return _parse_results(json.loads(cached))
        except (ValueError, AttributeError):
            pass  # damaged cache entry: treat as a miss

    if _count_today_web_searches() >= _daily_cap():
        raise WebSearchBudgetExceeded(f"Daily web search cap reached ({_daily_cap()} calls today).")

    last_error = "unknown"
    for attempt in range(3):  # 1 try + 2 retries
        try:
            response = _run_tavily_query(query, max_results)
            results = _parse_results(response)
            _cache_set(key, json.dumps(response))
            _log_event("web_search", {"query": query})
            return results
        except WebSearchBudgetExceeded:
            raise
        except Exception as exc:  # network / API errors: retry, then give up softly
            last_error = f"{type(exc).__name__}: {exc}"
        if attempt < 2:
            import time

            time.sleep(0.5 * (2**attempt))
    _log_event("web_search_error", {"query": query, "error": last_error})
    return []


@tool
def web_search(query: str) -> str:
    """Search the web for a book, thesis, report or paper that is not in Crossref or
    OpenAlex. Returns up to 5 results as 'title | url | snippet' lines."""
    try:
        results = tavily_search(query, max_results=5)
    except WebSearchBudgetExceeded:
        return "web search limit reached"
    except Exception as exc:
        return f"web search failed: {type(exc).__name__}: {exc}"
    if not results:
        return "no web results found"
    return "\n".join(f"{r.title} | {r.url} | {r.content}" for r in results)
