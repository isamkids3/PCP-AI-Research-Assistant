"""Web search via Tavily (Section 10b). Owner: Person C.

We wrap the SDK ourselves (not the ready-made LangChain Tavily tool) to control
caching, the daily budget and logging. basic search only (1 credit).
Privacy rule: only short queries go to Tavily — never thesis text or PDF content."""

from __future__ import annotations

from core.schemas import WebResult


class WebSearchBudgetExceeded(Exception):
    """Raised when today's web_search event count >= WEB_SEARCH_DAILY_CAP."""


def tavily_search(query: str, max_results: int = 5) -> list[WebResult]:
    """Call TavilyClient(...).search(query, search_depth='basic', max_results=...,
    include_answer=False, include_raw_content=False).
    - Cache by sha256(query) in the cache table (repeat queries cost nothing).
    - Check today's web_search event count first; raise WebSearchBudgetExceeded
      if >= WEB_SEARCH_DAILY_CAP.
    - Log event 'web_search' with the query (NOT the results).
    - Timeout 20 s, 2 retries, never crash the app."""
    raise NotImplementedError("owner: C")
