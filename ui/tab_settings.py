"""Settings tab (Section 11). Owner: Person D."""

from __future__ import annotations

import streamlit as st

from core import events, settings
from ui.components import page_header

LANGUAGES = {"EN": "English", "BM": "Bahasa Melayu"}
CITATION_STYLES = ["APA7", "NUMERIC"]
FLAGS = [
    "tab_library",
    "tab_references",
    "tab_feedback",
    "tab_discover",
    "tab_ask",
    "tab_settings",
    "tab_usage",
    "web_search_refs",
    "web_search_ask",
]


def _save(key: str, value: str) -> None:
    try:
        settings.set_setting(key, value)
        events.log_event("settings_changed", {key: value})
        st.rerun()
    except Exception as exc:  # noqa: BLE001 — never crash the app
        st.error(f"Could not save: {exc}")


def render() -> None:
    page_header("Settings", "Changes save as soon as you make them and apply to every tab.")

    language = settings.get_setting("language", "EN") or "EN"
    new_language = st.radio(
        "Output language",
        list(LANGUAGES),
        format_func=lambda k: LANGUAGES[k],
        index=list(LANGUAGES).index(language) if language in LANGUAGES else 0,
        horizontal=True,
        help="All AI-written summaries, actions and answers use this language. "
        "Quotes stay verbatim in the source's original language.",
    )
    if new_language != language:
        _save("language", new_language)

    style = settings.get_setting("citation_style", "APA7") or "APA7"
    new_style = st.radio(
        "Citation style",
        CITATION_STYLES,
        index=CITATION_STYLES.index(style) if style in CITATION_STYLES else 0,
        horizontal=True,
    )
    if new_style != style:
        _save("citation_style", new_style)

    inclusion = settings.get_setting("inclusion_criteria", "") or ""
    new_inclusion = st.text_area(
        "Inclusion criteria",
        value=inclusion,
        height=120,
        help="Topic, methods, years, population, language — used to screen snowballing candidates.",
    )
    if new_inclusion != inclusion and new_inclusion.strip():
        _save("inclusion_criteria", new_inclusion)

    chapters = settings.get_setting("chapters", "") or ""
    new_chapters = st.text_area(
        "Thesis chapters",
        value=chapters,
        height=80,
        help="Semicolon-separated, e.g. '1 Introduction; 2 Literature Review'. "
        "Used to group supervisor feedback.",
    )
    if new_chapters != chapters and new_chapters.strip():
        _save("chapters", new_chapters)

    st.divider()
    st.subheader("Feature flags")
    st.caption("Toggles save immediately. Tab flags show/hide tabs for every user.")
    for name in FLAGS:
        # flag(name) reads the key "flag_<name>", so the write must use the same key —
        # otherwise the toggle never matches the stored value and reruns forever.
        current = settings.flag(name, default=False)
        new_value = st.toggle(name, value=current, key=f"toggle_{name}")
        if new_value != current:
            _save(f"flag_{name}", "true" if new_value else "false")
