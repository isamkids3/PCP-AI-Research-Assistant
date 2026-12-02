"""Supabase client + DB helpers. Owner: Person D.

All helpers fail soft: a database problem raises DBError, which callers turn
into a friendly st.error (never crash the app — Section 2).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import streamlit as st

if TYPE_CHECKING:
    from supabase import Client

PAGE_BATCH_SIZE = 50
SELECT_PAGE_SIZE = 1000  # Supabase's default max rows per response


class DBError(RuntimeError):
    """Raised when Supabase is unreachable or a query fails."""


@st.cache_resource(show_spinner=False)
def get_client() -> Client:
    """Build (once) the Supabase client from st.secrets (SUPABASE_URL / SUPABASE_KEY)."""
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

        return create_client(url, key)
    except Exception as exc:  # noqa: BLE001 — any SDK/network failure is a DBError
        raise DBError(f"Could not connect to Supabase: {exc}") from exc


def _run(query: Any, what: str) -> Any:
    """Execute a query chain, mapping any failure to DBError."""
    try:
        response = query.execute()
        return response.data or []
    except DBError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise DBError(f"Could not {what}: {exc}") from exc


def list_papers(status: str | None = None) -> list[dict]:
    """List papers, optionally filtered by status."""
    query = get_client().table("papers").select("*").order("created_at", desc=True)
    if status is not None:
        query = query.eq("status", status)
    return _run(query, "list papers")


def get_pages(paper_id: str) -> dict[int, str]:
    """Return {page_no: text} for a paper."""
    query = (
        get_client()
        .table("pages")
        .select("page_no, text")
        .eq("paper_id", paper_id)
        .order("page_no")
    )
    rows = _run(query, f"read pages for paper {paper_id}")
    return {row["page_no"]: row["text"] or "" for row in rows}


def insert_paper(row: dict) -> str:
    """Insert a paper row, return its id."""
    rows = _run(get_client().table("papers").insert(row), "insert paper")
    if not rows or "id" not in rows[0]:
        raise DBError("Paper insert returned no id.")
    return str(rows[0]["id"])


def insert_pages(paper_id: str, pages: dict[int, str]) -> None:
    """Insert page rows for a paper, in batches of PAGE_BATCH_SIZE rows."""
    items = [{"paper_id": paper_id, "page_no": no, "text": text} for no, text in pages.items()]
    client = get_client()
    for start in range(0, len(items), PAGE_BATCH_SIZE):
        batch = items[start : start + PAGE_BATCH_SIZE]
        _run(client.table("pages").insert(batch), f"insert pages batch for {paper_id}")


def upsert_rows(table: str, rows: list[dict], on_conflict: str | None = None) -> list[dict]:
    """Upsert rows into `table` (optionally with an ON CONFLICT column list)."""
    if on_conflict:
        query = get_client().table(table).upsert(rows, on_conflict=on_conflict)
    else:
        query = get_client().table(table).upsert(rows)
    return _run(query, f"upsert rows into {table}")


def select_rows(table: str, columns: str = "*", **filters: Any) -> list[dict]:
    """Select rows from `table`; each **filters kwarg is an equality condition.

    Note: PostgREST caps one response (1000 rows on Supabase by default) — use
    select_all() when the table can grow past that."""
    query = get_client().table(table).select(columns)
    for column, value in filters.items():
        query = query.eq(column, value)
    return _run(query, f"select rows from {table}")


def select_all(
    table: str,
    columns: str = "*",
    *,
    order_by: str = "id",
    since: tuple[str, str] | None = None,
    page_size: int = SELECT_PAGE_SIZE,
    **filters: Any,
) -> list[dict]:
    """Select every matching row, paging past the per-response row cap.

    `since` = (column, iso_timestamp) adds a `column >= timestamp` filter."""
    client = get_client()
    rows: list[dict] = []
    start = 0
    while True:
        query = client.table(table).select(columns)
        for column, value in filters.items():
            query = query.eq(column, value)
        if since is not None:
            query = query.gte(since[0], since[1])
        query = query.order(order_by).range(start, start + page_size - 1)
        batch = _run(query, f"select rows from {table}")
        rows.extend(batch)
        if len(batch) < page_size:
            return rows
        start += page_size


def count_rows(table: str, since: tuple[str, str] | None = None, **filters: Any) -> int:
    """Exact row count computed by the database (no row cap)."""
    query = get_client().table(table).select("id", count="exact").limit(1)
    for column, value in filters.items():
        query = query.eq(column, value)
    if since is not None:
        query = query.gte(since[0], since[1])
    try:
        return int(query.execute().count or 0)
    except Exception as exc:  # noqa: BLE001
        raise DBError(f"Could not count rows in {table}: {exc}") from exc


def update_rows(table: str, values: dict, **filters: Any) -> list[dict]:
    """UPDATE `table` SET values WHERE each **filters equality holds (never inserts)."""
    if not filters:
        raise DBError("update_rows needs at least one filter.")
    query = get_client().table(table).update(values)
    for column, value in filters.items():
        query = query.eq(column, value)
    return _run(query, f"update rows in {table}")


def get_pages_for(paper_ids: list[str]) -> dict[str, dict[int, str]]:
    """{paper_id: {page_no: text}} for several papers in paged queries (no N+1)."""
    result: dict[str, dict[int, str]] = {pid: {} for pid in paper_ids}
    if not paper_ids:
        return result
    client = get_client()
    start = 0
    while True:
        query = (
            client.table("pages")
            .select("paper_id, page_no, text")
            .in_("paper_id", list(paper_ids))
            .order("paper_id")
            .order("page_no")
            .range(start, start + SELECT_PAGE_SIZE - 1)
        )
        batch = _run(query, "read pages")
        for row in batch:
            result.setdefault(str(row["paper_id"]), {})[row["page_no"]] = row["text"] or ""
        if len(batch) < SELECT_PAGE_SIZE:
            return result
        start += SELECT_PAGE_SIZE


RESET_FUNCTION = "reset_all_data"
RESET_SETUP_HINT = (
    "Reset isn't set up yet: run sql/02_d_reset_all_data.sql in the Supabase SQL editor first."
)


def reset_all_data() -> None:
    """Wipe every record (keeping feature flags) via the reset_all_data() database
    function: one transaction, so it either fully succeeds or deletes nothing.
    Raises DBError; a clear setup hint when the function hasn't been created yet."""
    try:
        get_client().rpc(RESET_FUNCTION).execute()
    except DBError:
        raise
    except Exception as exc:  # noqa: BLE001
        text = str(exc)
        if "PGRST202" in text or "Could not find the function" in text:
            raise DBError(RESET_SETUP_HINT) from exc
        raise DBError(f"Could not reset the data: {exc}") from exc
