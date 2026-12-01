"""Small reusable UI pieces with one consistent look. Owner: Person D.

The CSS classes used here (`rr-*`) are defined in ui/style.py, which app.py applies
once per run. Status styling is the same everywhere and never relies on colour
alone: every badge has an icon AND a text label.

    verified                          -> green  ✅
    unverified, possible_match        -> amber  ⚠️
    not_found, mismatch, issue        -> red    ❌
    found_online, web                 -> grey   🌐

Usage:
    page_header("Ask my library", "Answers from your own papers, with page citations.")
    st.markdown(f"{status_badge('verified')} **{title}**", unsafe_allow_html=True)
    st.expander(f"{status_text('possible_match')} — {title}")   # plain text, no HTML
    empty_state("No feedback items yet.", "Paste your supervisor's comments above.")
    info_note("Web search sends your query (not your files) to Tavily.")
"""

from __future__ import annotations

from html import escape
from typing import NamedTuple

import streamlit as st


class Status(NamedTuple):
    icon: str
    label: str
    tone: str  # green | amber | red | grey (CSS modifier in ui/style.py)


# Every status SPEC.md uses: the reference-check statuses (Section 4.4 / 6), plus the
# verified/unverified marks on quotes and feedback items (Sections 5, 7, 10), plus web
# results (Section 10b).
STATUSES: dict[str, Status] = {
    "verified": Status("✅", "Verified", "green"),
    "unverified": Status("⚠️", "Unverified", "amber"),
    "possible_match": Status("⚠️", "Possible match", "amber"),
    "mismatch": Status("❌", "Mismatch", "red"),
    "not_found": Status("❌", "Not found", "red"),
    "issue": Status("❌", "Issue", "red"),
    "found_online": Status("🌐", "Found online", "grey"),
    "web": Status("🌐", "Web source — not verified", "grey"),
}

# Anything unexpected is shown as "needs checking", never as verified.
_UNKNOWN = Status("⚠️", "", "amber")


def _status(status: str | bool | None) -> Status:
    """Look a status up; booleans mean verified (True) / unverified (False)."""
    if isinstance(status, bool):
        return STATUSES["verified" if status else "unverified"]
    key = (status or "").strip().lower().replace(" ", "_")
    if key in STATUSES:
        return STATUSES[key]
    label = (status or "unknown").replace("_", " ").strip().capitalize() or "Unknown"
    return _UNKNOWN._replace(label=label)


def status_text(status: str | bool | None) -> str:
    """Plain-text badge, e.g. '✅ Verified' — for places that can't render HTML
    (expander labels, dataframe cells, st.metric labels, captions)."""
    info = _status(status)
    return f"{info.icon} {info.label}"


def status_badge(status: str | bool | None) -> str:
    """HTML badge, e.g. <span class="rr-badge rr-badge--green">✅ Verified</span>.

    Returns a string so it can sit inline next to other text; render it with
    st.markdown(..., unsafe_allow_html=True). Accepts a SPEC status name or a bool
    (True = verified, False = unverified)."""
    info = _status(status)
    return (
        f'<span class="rr-badge rr-badge--{info.tone}">'
        f'<span aria-hidden="true">{info.icon}</span>{escape(info.label)}</span>'
    )


def page_header(title: str, subtitle: str | None = None) -> None:
    """Tab title (serif, h2) with an optional one-line subtitle and a hairline rule."""
    sub = f"<p>{escape(subtitle)}</p>" if subtitle else ""
    st.markdown(
        f'<div class="rr-page-header"><h2>{escape(title)}</h2>{sub}</div>',
        unsafe_allow_html=True,
    )


def empty_state(message: str, hint: str | None = None) -> None:
    """A calm placeholder for "nothing here yet", with an optional next step."""
    tail = f"<span>{escape(hint)}</span>" if hint else ""
    st.markdown(
        f'<div class="rr-empty" role="status"><strong>{escape(message)}</strong>{tail}</div>',
        unsafe_allow_html=True,
    )


def info_note(text: str) -> None:
    """A small side note (privacy notices, known limitations). The text is shown
    exactly as given — use it for wording SPEC.md fixes."""
    st.markdown(f'<div class="rr-note">{escape(text)}</div>', unsafe_allow_html=True)
