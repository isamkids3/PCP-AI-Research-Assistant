"""OpenAlex API client. Owner: Person C.

Respect OpenAlex politely: mailto=CONTACT_EMAIL on every request, send
OPENALEX_API_KEY as api_key param if present in secrets, sleep 0.2 s between
calls, timeout 20 s, 2 retries, cache everything. Never crash the app."""

from __future__ import annotations


def get_work(doi_or_id: str) -> dict | None:
    """GET https://api.openalex.org/works/doi:{doi} (or by OpenAlex id)."""
    raise NotImplementedError("owner: C")


def search_works(query: str, per_page: int = 3) -> list[dict]:
    """GET https://api.openalex.org/works?search={query}&per-page={per_page}."""
    raise NotImplementedError("owner: C")


def search_by_author_year(surname: str, year: int) -> list[dict]:
    """Search OpenAlex works by first-author surname + publication year."""
    raise NotImplementedError("owner: C")


def get_referenced_works(openalex_id: str) -> list[dict]:
    """Backward snowballing: referenced_works of a work (batch fetch, up to 50/call)."""
    raise NotImplementedError("owner: C")


def get_citing_works(openalex_id: str, limit: int = 25) -> list[dict]:
    """Forward snowballing: works citing this one
    (filter=cites:{id}&sort=cited_by_count:desc&per-page={limit})."""
    raise NotImplementedError("owner: C")


def rebuild_abstract(inverted_index: dict | None) -> str | None:
    """Rebuild abstract text from OpenAlex abstract_inverted_index (word -> [positions]);
    place each word at its positions and join with spaces. None if missing."""
    raise NotImplementedError("owner: C")
