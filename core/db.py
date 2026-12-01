"""Supabase client + DB helpers. Owner: Person D.

All helpers fail soft: a database problem raises DBError, which callers turn
into a friendly st.error (never crash the app — Section 2).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import streamlit as st

if TYPE_CHECKING:
    from supabase import Client

_client: Client | None = None


class DBError(RuntimeError):
    """Raised when Supabase is unreachable or a query fails."""


def get_client() -> Client:
    """Build the Supabase client from st.secrets (SUPABASE_URL / SUPABASE_KEY)."""
    global _client
    if _client is not None:
        return _client
    try:
        url = st.secrets["SUPABASE_URL"]
        key = st.secrets["SUPABASE_KEY"]
    except (KeyError, FileNotFoundError) as exc:
        raise DBError(
            "SUPABASE_URL / SUPABASE_KEY missing from .streamlit/secrets.toml — "
            "copy secrets.example.toml and fill in the Supabase project values."
        ) from exc
    try:
        from supabase import create_client

        _client = create_client(url, key)
    except Exception as exc:  # noqa: BLE001 — any SDK/network failure is a DBError
        raise DBError(f"Could not connect to Supabase: {exc}") from exc
    return _client


def list_papers(status: str | None = None) -> list[dict]:
    """List papers, optionally filtered by status."""
    try:
        query = get_client().table("papers").select("*").order("created_at", desc=True)
        if status is not None:
            query = query.eq("status", status)
        response = query.execute()
        return list(response.data or [])
    except DBError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise DBError(f"Could not list papers: {exc}") from exc


def get_pages(paper_id: str) -> dict[int, str]:
    """Return {page_no: text} for a paper."""
    try:
        response = (
            get_client()
            .table("pages")
            .select("page_no, text")
            .eq("paper_id", paper_id)
            .order("page_no")
            .execute()
        )
        return {row["page_no"]: row["text"] or "" for row in (response.data or [])}
    except DBError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise DBError(f"Could not read pages for paper {paper_id}: {exc}") from exc


def insert_paper(row: dict) -> str:
    """Insert a paper row, return its id."""
    try:
        response = get_client().table("papers").insert(row).execute()
        data = response.data or []
        if not data or "id" not in data[0]:
            raise DBError("Paper insert returned no id.")
        return str(data[0]["id"])
    except DBError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise DBError(f"Could not insert paper: {exc}") from exc
