"""Supabase client + DB helpers. Owner: Person D."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from supabase import Client


def get_client() -> Client:
    """Build the Supabase client from st.secrets (SUPABASE_URL / SUPABASE_KEY)."""
    raise NotImplementedError("owner: D")


def list_papers(status: str | None = None) -> list[dict]:
    """List papers, optionally filtered by status."""
    raise NotImplementedError("owner: D")


def get_pages(paper_id: str) -> dict[int, str]:
    """Return {page_no: text} for a paper."""
    raise NotImplementedError("owner: D")


def insert_paper(row: dict) -> str:
    """Insert a paper row, return its id."""
    raise NotImplementedError("owner: D")
