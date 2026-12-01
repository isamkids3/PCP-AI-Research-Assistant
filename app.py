"""PhD Research Assistant — Streamlit app (Owner: Person D, FROZEN after Step 0).

Password gate, sidebar with language setting, and one tab per feature. A tab is
shown only if flag("tab_<name>") is true, so unfinished tabs stay hidden — owners
switch their tab on by setting flag_tab_<name> = 'true' in the settings table.
Never change this file during the build day."""

import streamlit as st

import core.settings as settings
from ui.tab_ask import render as render_ask
from ui.tab_discover import render as render_discover
from ui.tab_feedback import render as render_feedback
from ui.tab_library import render as render_library
from ui.tab_references import render as render_references
from ui.tab_settings import render as render_settings
from ui.tab_usage import render as render_usage


def check_password() -> bool:
    """Password gate using st.secrets['APP_PASSWORD']; auth state in session."""
    if st.session_state.get("authenticated"):
        return True
    password = st.text_input("Password", type="password")
    if password:
        try:
            if password == st.secrets["APP_PASSWORD"]:
                st.session_state["authenticated"] = True
                st.rerun()
        except KeyError:
            st.error("APP_PASSWORD is not set in secrets.")
    return False


def main() -> None:
    st.set_page_config(page_title="PhD Research Assistant", layout="wide")
    if not check_password():
        st.stop()

    # Global language setting (EN/BM) in the sidebar.
    language = settings.get_setting("language", default="EN") or "EN"
    st.sidebar.title("PhD Research Assistant")
    st.sidebar.selectbox(
        "Output language",
        options=["EN", "BM"],
        index=0 if language == "EN" else 1,
        key="sidebar_language",
    )

    tabs = [
        ("library", "Library & Matrix", render_library),
        ("references", "Reference Checker", render_references),
        ("feedback", "Feedback", render_feedback),
        ("discover", "Discover", render_discover),
        ("ask", "Ask", render_ask),
        ("settings", "Settings", render_settings),
        ("usage", "Usage", render_usage),
    ]
    visible = [(name, label, fn) for name, label, fn in tabs if settings.flag(f"tab_{name}")]
    if not visible:
        st.info("No tabs are enabled yet. Set flag_tab_<name> = 'true' in the settings table.")
        return

    tab_objects = st.tabs([label for _, label, _ in visible])
    for tab, (name, _label, render_fn) in zip(tab_objects, visible):
        with tab:
            try:
                render_fn()
            except Exception as exc:  # noqa: BLE001 — one broken tab must not break others
                st.error(f"Something went wrong: {exc}")


main()
