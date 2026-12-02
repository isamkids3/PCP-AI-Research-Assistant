"""Settings tab (Section 11). Owner: Person D."""

from __future__ import annotations

import streamlit as st

from core import events, settings
from features import data_reset
from ui.components import page_header

RESET_OPEN_KEY = "reset_dialog_open"
RESET_STEP_KEY = "reset_step"
RESET_NOTICE_KEY = "reset_notice"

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

    _danger_zone()


def _danger_zone() -> None:
    """Reset all data, behind two confirmations (see _reset_dialog)."""
    st.divider()
    st.subheader("Reset all data")
    st.caption(
        "Deletes every paper, check, feedback item, Discover run, question and usage event, "
        "and resets these settings — a clean slate for a new user. Feature flags are kept."
    )
    notice = st.session_state.pop(RESET_NOTICE_KEY, None)
    if notice:
        st.success(notice, icon=":material/check_circle:")
    st.button(
        "Reset all data…", icon=":material/delete_forever:", key="reset_open", on_click=_open_reset
    )
    # The open state lives in the session, so the dialog survives any rerun until it is
    # cancelled, dismissed (×/Esc/outside click) or the reset succeeds.
    if st.session_state.get(RESET_OPEN_KEY):
        _reset_dialog()


def _open_reset() -> None:
    st.session_state[RESET_OPEN_KEY] = True
    st.session_state[RESET_STEP_KEY] = 1  # every opening starts at confirmation 1
    st.session_state.pop("reset_confirm_text", None)


def _close_reset() -> None:
    st.session_state[RESET_OPEN_KEY] = False
    st.session_state[RESET_STEP_KEY] = 1


@st.dialog("Reset all data?", width="medium", on_dismiss=_close_reset)
def _reset_dialog() -> None:
    """Two confirmations: 1) see what will go and Continue; 2) type RESET and delete."""
    try:
        counts = data_reset.data_counts()
    except Exception as exc:  # noqa: BLE001 — never crash the app
        st.error(f"Could not read your data: {exc}", icon=":material/error:")
        return

    if st.session_state.get(RESET_STEP_KEY, 1) == 1:
        st.markdown("**This deletes:**")
        st.markdown(
            "- " + data_reset.describe(counts) + "\n"
            "- every paper's pages and matrix, reference results and Discover candidates\n"
            "- the saved API/LLM cache\n"
            "- your language, citation style, inclusion criteria and chapter list "
            "(back to defaults)"
        )
        st.markdown("**This keeps:** the feature flags (which tabs are on) and the app password.")
        cancel, go_on = st.columns(2)
        cancel.button("Cancel", width="stretch", key="reset_cancel_1", on_click=_close_reset)
        go_on.button(
            "Continue",
            type="primary",
            width="stretch",
            key="reset_continue",
            on_click=lambda: st.session_state.__setitem__(RESET_STEP_KEY, 2),
        )
        return

    st.warning(
        "This permanently deletes everything listed. It can't be undone.",
        icon=":material/warning:",
    )
    typed = st.text_input(
        "Type RESET to confirm", key="reset_confirm_text", live=True, autocomplete="off"
    )
    cancel, delete = st.columns(2)
    cancel.button("Cancel", width="stretch", key="reset_cancel_2", on_click=_close_reset)
    if delete.button(
        "Delete everything permanently",
        type="primary",
        width="stretch",
        icon=":material/delete_forever:",
        disabled=not data_reset.final_button_enabled(typed),
        key="reset_delete",
    ):
        try:
            with st.spinner("Deleting everything…"):
                data_reset.reset_everything(counts)
        except Exception as exc:  # noqa: BLE001 — the wipe is atomic: nothing was deleted
            st.error(f"Nothing was deleted. {exc}", icon=":material/error:")
            return
        _close_reset()
        st.session_state[RESET_NOTICE_KEY] = "All data deleted — the app is a clean slate."
        st.rerun()  # full rerun: the dialog closes and every tab shows its empty state
