"""PhD Research Assistant — Streamlit app (Owner: Person D, FROZEN after Step 0).

Password page (ui/login.py), sidebar with language setting and Exit, and one tab
per feature. A tab is shown only if flag("tab_<name>") is true, so unfinished tabs
stay hidden — owners switch their tab on by setting flag_tab_<name> = 'true' in the
settings table.
Never change this file during the build day."""

import streamlit as st

import core.settings as settings
from ui.login import check_password, exit_app
from ui.style import apply_style
from ui.tab_ask import render as render_ask
from ui.tab_discover import render as render_discover
from ui.tab_feedback import render as render_feedback
from ui.tab_library import render as render_library
from ui.tab_references import render as render_references
from ui.tab_settings import render as render_settings
from ui.tab_usage import render as render_usage


def _save_sidebar_language() -> None:
    """Persist the sidebar choice: it is the same global setting as the Settings tab."""
    try:
        settings.set_setting("language", st.session_state["sidebar_language"])
    except Exception as exc:  # noqa: BLE001 — never crash the app
        st.sidebar.error(f"Could not save the language: {exc}")


def main() -> None:
    st.set_page_config(
        page_title="PhD Research Assistant",
        page_icon=":material/local_library:",
        layout="wide",
    )
    apply_style()  # app-wide CSS (ui/style.py), the password page included
    if not check_password():  # the password page (ui/login.py)
        st.stop()

    # Global language setting (EN/BM) in the sidebar.
    # The stored setting is the source of truth; syncing it into the widget state on
    # every run keeps the sidebar right after the Settings tab changes the language.
    st.session_state["sidebar_language"] = settings.output_language_code()
    st.sidebar.title("PhD Research Assistant")
    st.sidebar.selectbox(
        "Output language",
        options=["EN", "BM"],
        key="sidebar_language",
        on_change=_save_sidebar_language,
    )
    st.sidebar.divider()
    st.sidebar.button("Exit", on_click=exit_app, icon=":material/logout:")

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
