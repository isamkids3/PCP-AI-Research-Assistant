"""Crossref API client. Owner: Person B.

Include mailto=CONTACT_EMAIL on every request, timeout 20 s, 2 retries,
cache everything in the DB. Never crash the app."""

from __future__ import annotations


def get_by_doi(doi: str) -> dict | None:
    """GET https://api.crossref.org/works/{doi}. None on 404 or error."""
    raise NotImplementedError("owner: B")


def search_bibliographic(query: str, rows: int = 3) -> list[dict]:
    """GET https://api.crossref.org/works?query.bibliographic={query}&rows={rows}."""
    raise NotImplementedError("owner: B")
