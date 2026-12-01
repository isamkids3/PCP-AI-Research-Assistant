"""Usage tab (Section 11). Owner: Person D.

Evidence of real use: counts per event type, events per day, the last 50
events, and web-search budget usage against WEB_SEARCH_DAILY_CAP.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pandas as pd
import streamlit as st

from core.db import select_rows

WEB_CAP_KEY = "WEB_SEARCH_DAILY_CAP"


def _events() -> list[dict]:
    return select_rows("events")


def _parse_dt(value: object) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _web_search_usage(events: list[dict]) -> tuple[int, int, int]:
    """Return (today, this_month, cap) web_search counts."""
    try:
        cap = int(st.secrets[WEB_CAP_KEY])
    except (KeyError, FileNotFoundError, ValueError):
        cap = 100
    now = datetime.now(UTC)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    today = month = 0
    for event in events:
        if event.get("event_type") != "web_search":
            continue
        when = _parse_dt(event.get("created_at"))
        if when is None:
            continue
        if when >= today_start:
            today += 1
        if when >= month_start:
            month += 1
    return today, month, cap


def render() -> None:
    st.header("Usage")
    try:
        events = _events()
    except Exception as exc:  # noqa: BLE001 — never crash the app
        st.error(f"Something went wrong: {exc}")
        return

    if not events:
        st.info("No events recorded yet.")
        return

    # Counts per event type
    counts: dict[str, int] = {}
    for event in events:
        counts[event["event_type"]] = counts.get(event["event_type"], 0) + 1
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
    today, month, cap = _web_search_usage(events)
    st.subheader("Web search budget")
    st.metric("Used today", today, f"of {cap} cap")
    st.metric("Used this month", month, f"of {cap * 30} (approx.)")
    if today >= cap:
        st.warning("Daily web search cap reached — searches are paused until tomorrow.")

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
        st.caption("No dated events yet.")

    # Last 50 events
    st.subheader("Last 50 events")

    def _sort_key(event: dict) -> str:
        return str(event.get("created_at") or "")

    recent = sorted(events, key=_sort_key, reverse=True)[:50]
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
