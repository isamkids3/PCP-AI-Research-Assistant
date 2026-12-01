"""Usage tab (Section 11). Owner: Person D.

Evidence of real use: counts per event type, events per day, the last 50
events, and web-search budget usage against WEB_SEARCH_DAILY_CAP.

Events are read with core.db.select_all (paged), so the numbers stay right after
the table passes Supabase's 1000-rows-per-response cap; the web-search budget uses
database-side counts.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pandas as pd
import streamlit as st

from core.db import count_rows, select_all
from ui.components import empty_state, page_header

WEB_CAP_KEY = "WEB_SEARCH_DAILY_CAP"


def _events() -> list[dict]:
    """Every event's type and time (paged past the per-response row cap)."""
    return select_all("events", "id, event_type, created_at")


def _recent_events(limit: int = 50) -> list[dict]:
    from core.db import get_client

    return (
        get_client()
        .table("events")
        .select("event_type, detail, created_at")
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
        .data
        or []
    )


def _parse_dt(value: object) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _web_cap() -> int:
    try:
        return int(st.secrets[WEB_CAP_KEY])
    except (KeyError, FileNotFoundError, ValueError):
        return 100


def _web_search_usage() -> tuple[int, int, int]:
    """Return (today, this_month, cap) web_search counts, counted by the database."""
    now = datetime.now(UTC)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    today = count_rows(
        "events", since=("created_at", today_start.isoformat()), event_type="web_search"
    )
    month = count_rows(
        "events", since=("created_at", month_start.isoformat()), event_type="web_search"
    )
    return today, month, _web_cap()


def render() -> None:
    page_header("Usage", "Evidence of real use: what was done in the app, and when.")
    try:
        events = _events()
    except Exception as exc:  # noqa: BLE001 — never crash the app
        st.error(f"Something went wrong: {exc}")
        return

    if not events:
        empty_state("No events recorded yet.", "Every action in the app is logged here.")
        return

    # Counts per event type
    counts: dict[str, int] = {}
    for event in events:
        event_type = event.get("event_type") or "unknown"
        counts[event_type] = counts.get(event_type, 0) + 1
    st.subheader("Counts per event type")
    st.dataframe(
        pd.DataFrame(
            sorted(counts.items(), key=lambda kv: -kv[1]),
            columns=["event_type", "count"],
        ),
        hide_index=True,
        use_container_width=True,
    )

    # Web search budget
    st.subheader("Web search budget")
    try:
        today, month, cap = _web_search_usage()
        st.metric("Used today", today, f"of {cap} cap")
        st.metric("Used this month", month, f"of {cap * 30} (approx.)")
        if today >= cap:
            st.warning("Daily web search cap reached — searches are paused until tomorrow.")
    except Exception as exc:  # noqa: BLE001
        st.error(f"Could not count web searches: {exc}")

    # Events per day
    st.subheader("Events per day")
    per_day: dict[str, int] = {}
    for event in events:
        when = _parse_dt(event.get("created_at"))
        if when is None:
            continue
        per_day[when.date().isoformat()] = per_day.get(when.date().isoformat(), 0) + 1
    if per_day:
        # fill a continuous date range so the chart shows gaps as zero
        dates = sorted(per_day)
        start = datetime.fromisoformat(dates[0]).date()
        end = datetime.fromisoformat(dates[-1]).date()
        rows = []
        day, step = start, timedelta(days=1)
        while day <= end:
            key = day.isoformat()
            rows.append({"date": key, "events": per_day.get(key, 0)})
            day += step
        st.bar_chart(pd.DataFrame(rows).set_index("date"))
    else:
        empty_state("No dated events yet.")

    # Last 50 events
    st.subheader("Last 50 events")
    try:
        recent = _recent_events()
    except Exception as exc:  # noqa: BLE001
        st.error(f"Could not load recent events: {exc}")
        return
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "time": event.get("created_at", ""),
                    "event_type": event.get("event_type", ""),
                    "detail": str(event.get("detail", ""))[:200],
                }
                for event in recent
            ]
        ),
        hide_index=True,
        use_container_width=True,
    )
