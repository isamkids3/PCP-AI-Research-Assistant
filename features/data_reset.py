"""Reset all data: a clean slate for a new user (logic only; UI in ui/tab_settings.py).
Owner: Person D.

The wipe itself is the reset_all_data() database function (sql/02_d_reset_all_data.sql):
one transaction, so it either fully succeeds or deletes nothing. Feature flags are kept.
After a successful wipe this module clears every in-app cache and this session's stored
UI state (but not the password sign-in), then records one 'data_reset' event.
"""

from __future__ import annotations

import streamlit as st

from core import db, events, settings

# Area label -> table whose row count is shown in the confirmation.
COUNTED_AREAS: dict[str, str] = {
    "papers": "papers",
    "reference checks": "ref_check_runs",
    "feedback items": "feedback_items",
    "Discover runs": "snowball_runs",
    "questions asked": "qa_log",
    "usage events": "events",
}

# Session keys that survive a reset: staying signed in through the password page.
KEEP_SESSION_KEYS = {"authenticated"}


def data_counts() -> dict[str, int]:
    """How much there is to delete, per area (database-side counts). Raises DBError."""
    return {label: db.count_rows(table) for label, table in COUNTED_AREAS.items()}


def _clear_session_state() -> None:
    for key in list(st.session_state.keys()):
        if key not in KEEP_SESSION_KEYS:
            del st.session_state[key]


def reset_everything(counts: dict[str, int] | None = None) -> dict[str, int]:
    """Wipe all data, then clear caches and session state and log 'data_reset'.

    `counts` are the figures already shown to the user (taken now if not given).
    Raises DBError if the wipe fails — in that case nothing was deleted and nothing
    else here runs."""
    counts = dict(counts) if counts is not None else data_counts()
    db.reset_all_data()  # atomic; raises before anything below on failure

    st.cache_data.clear()  # library summary, connections graph
    st.cache_resource.clear()  # Ask search index (and the DB client, rebuilt on demand)
    settings.clear_cache()  # language, criteria, chapters now fall back to defaults
    _clear_session_state()
    events.log_event("data_reset", counts)  # the first event of the clean slate
    return counts


def describe(counts: dict[str, int]) -> str:
    """'12 papers · 3 reference checks · …' for the confirmation dialog."""
    return " · ".join(f"{count} {label}" for label, count in counts.items())


def final_button_enabled(typed: str | None) -> bool:
    """The last step only unlocks when the user types RESET exactly."""
    return typed == "RESET"
