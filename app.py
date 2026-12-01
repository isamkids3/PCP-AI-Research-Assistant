"""PhD Research Assistant — Streamlit app (Owner: Person D, FROZEN after Step 0).

Password gate, sidebar with language setting, and one tab per feature. A tab is
shown only if flag("tab_<name>") is true, so unfinished tabs stay hidden — owners
switch their tab on by setting flag_tab_<name> = 'true' in the settings table.
Never change this file during the build day."""

import hmac
import time

import streamlit as st

import core.settings as settings
from ui.tab_ask import render as render_ask
from ui.tab_discover import render as render_discover
from ui.tab_feedback import render as render_feedback
from ui.tab_library import render as render_library
from ui.tab_references import render as render_references
from ui.tab_settings import render as render_settings
from ui.tab_usage import render as render_usage

MAX_PASSWORD_ATTEMPTS = 5
LOCKOUT_SECONDS = 30


def check_password() -> bool:
    """Password gate using st.secrets['APP_PASSWORD']; auth state in session.

    Constant-time comparison, and after MAX_PASSWORD_ATTEMPTS wrong tries the
    session is locked for LOCKOUT_SECONDS."""
    if st.session_state.get("authenticated"):
        return True
    locked_until = st.session_state.get("password_locked_until", 0.0)
    if time.time() < locked_until:
        st.error(f"Too many attempts. Try again in {int(locked_until - time.time()) + 1} s.")
        return False
    password = st.text_input("Password", type="password")
    if password:
        try:
            expected = str(st.secrets["APP_PASSWORD"])
        except (KeyError, FileNotFoundError):
            st.error("APP_PASSWORD is not set in secrets.")
            return False
        if hmac.compare_digest(password.encode("utf-8"), expected.encode("utf-8")):
            st.session_state["authenticated"] = True
            st.session_state.pop("password_attempts", None)
            st.rerun()
        attempts = st.session_state.get("password_attempts", 0) + 1
        st.session_state["password_attempts"] = attempts
        if attempts >= MAX_PASSWORD_ATTEMPTS:
            st.session_state["password_attempts"] = 0
            st.session_state["password_locked_until"] = time.time() + LOCKOUT_SECONDS
        st.error("Wrong password.")
    return False


def _save_sidebar_language() -> None:
    """Persist the sidebar choice: it is the same global setting as the Settings tab."""
    try:
        settings.set_setting("language", st.session_state["sidebar_language"])
    except Exception as exc:  # noqa: BLE001 — never crash the app
        st.sidebar.error(f"Could not save the language: {exc}")


def main() -> None:
    st.set_page_config(page_title="PhD Research Assistant", layout="wide")
    if not check_password():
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
