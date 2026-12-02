"""Password page (the app's password gate: a shared password, not user accounts).
Owner: Person D.

A centred card with the app's name, a short description and a proper form. The
security behaviour is unchanged from the original gate in app.py:
- the password is compared with hmac.compare_digest (constant time);
- after MAX_PASSWORD_ATTEMPTS wrong tries the session is locked for LOCKOUT_SECONDS;
- auth state lives in st.session_state["authenticated"].
The password is checked only when the Enter button (or the Enter key) is pressed,
never per keystroke.
"""

from __future__ import annotations

import hmac
import time

import streamlit as st

MAX_PASSWORD_ATTEMPTS = 5
LOCKOUT_SECONDS = 30

APP_NAME = "PhD Research Assistant"
TITLE = "Welcome back"
SUBTITLE = (
    "Your literature matrix, reference checker, feedback tracker and library Q&A in one place."
)
FOOTER = "Private workspace · access by password"


def _expected_password() -> str | None:
    """APP_PASSWORD from secrets, or None when it isn't configured."""
    try:
        value = st.secrets["APP_PASSWORD"]
    except Exception:  # noqa: BLE001 — missing key or no secrets file at all
        return None
    return str(value) if value else None


def _seconds_locked() -> int:
    """Seconds left in a lockout (0 when not locked)."""
    remaining = st.session_state.get("password_locked_until", 0.0) - time.time()
    return int(remaining) + 1 if remaining > 0 else 0


def _register_failure() -> str:
    """Count a wrong attempt; lock the session after too many. Returns the message."""
    attempts = st.session_state.get("password_attempts", 0) + 1
    if attempts >= MAX_PASSWORD_ATTEMPTS:
        st.session_state["password_attempts"] = 0
        st.session_state["password_locked_until"] = time.time() + LOCKOUT_SECONDS
        return f"Too many attempts. Try again in {LOCKOUT_SECONDS} seconds."
    st.session_state["password_attempts"] = attempts
    left = MAX_PASSWORD_ATTEMPTS - attempts
    return f"That password isn't right — {left} attempt{'s' if left != 1 else ''} left."


def _header() -> None:
    st.markdown(
        f'<div class="rr-login-head">'
        f'<p class="rr-login-eyebrow">{APP_NAME}</p>'
        f'<h1 class="rr-login-title">{TITLE}</h1>'
        f'<p class="rr-login-sub">{SUBTITLE}</p>'
        f"</div>",
        unsafe_allow_html=True,
    )


def check_password() -> bool:
    """Return True once the password was entered; otherwise draw the page, return False."""
    if st.session_state.get("authenticated"):
        return True

    expected = _expected_password()
    # Centred in the viewport by CSS (.st-key-rr-login in ui/style.py), not by columns.
    with st.container(key="rr-login"):
        with st.container(border=True, key="rr-login-card"):
            _header()
            if expected is None:
                st.error(
                    "The password isn't set up yet: APP_PASSWORD is missing from the "
                    "app's secrets.",
                    icon=":material/error:",
                )
                return False

            locked = _seconds_locked()
            with st.form("login", border=False, enter_to_submit=True):
                password = st.text_input(
                    "Password",
                    type="password",
                    autocomplete="current-password",
                    placeholder="Enter the app password",
                    disabled=bool(locked),
                )
                submitted = st.form_submit_button(
                    "Enter", type="primary", width="stretch", disabled=bool(locked)
                )

            if locked:
                st.error(
                    f"Too many attempts. Try again in {locked} seconds.", icon=":material/lock:"
                )
            elif submitted:
                if password and hmac.compare_digest(
                    password.encode("utf-8"), expected.encode("utf-8")
                ):
                    st.session_state["authenticated"] = True
                    st.session_state.pop("password_attempts", None)
                    st.rerun()
                message = _register_failure() if password else "Type the password to enter."
                if _seconds_locked():
                    st.rerun()  # the lockout just started: redraw with the form disabled
                st.error(message, icon=":material/error:")
            st.caption(FOOTER)
    return False


def exit_app() -> None:
    """Forget the password for this session (the sidebar Exit button)."""
    st.session_state.pop("authenticated", None)
