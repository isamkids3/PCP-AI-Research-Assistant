"""Tests for ui/login.py (the password page) [D]. Runs the real page headlessly with
Streamlit's AppTest; the password is a test value set in AppTest's own secrets."""

from __future__ import annotations

import pytest
from streamlit.testing.v1 import AppTest

TEST_PASSWORD = "test-pass-123"


def _page():
    import streamlit as st

    from ui.login import check_password

    if check_password():
        st.write("PAST-THE-PASSWORD")


@pytest.fixture
def app() -> AppTest:
    at = AppTest.from_function(_page, default_timeout=20)
    at.secrets["APP_PASSWORD"] = TEST_PASSWORD
    return at.run()


def _enter(at: AppTest, password: str) -> AppTest:
    at.text_input[0].input(password)
    return at.button[0].click().run()


def _text(at: AppTest) -> str:
    return " ".join(m.value for m in at.markdown) + " " + " ".join(e.value for e in at.error)


def test_first_load_shows_the_password_page_without_errors(app):
    assert "Welcome back" in _text(app)
    assert "PhD Research Assistant" in _text(app)
    assert app.text_input[0].label == "Password"
    assert app.button[0].label == "Enter"
    assert len(app.error) == 0
    assert not app.exception


def test_correct_password_lets_you_in(app):
    at = _enter(app, TEST_PASSWORD)
    assert at.session_state["authenticated"] is True
    assert "PAST-THE-PASSWORD" in _text(at)


def test_wrong_password_shows_attempts_left(app):
    at = _enter(app, "nope")
    assert "That password isn't right — 4 attempts left." in _text(at)
    assert "authenticated" not in at.session_state
    assert "PAST-THE-PASSWORD" not in _text(at)


def test_empty_submit_is_not_counted(app):
    at = _enter(app, "")
    assert "Type the password to enter." in _text(at)
    assert "password_attempts" not in at.session_state


def test_typing_without_submitting_shows_no_error(app):
    app.text_input[0].input("wrong but not submitted")
    at = app.run()
    assert len(at.error) == 0


def test_five_wrong_tries_lock_the_form(app):
    at = app
    for _ in range(5):
        at = _enter(at, "nope")
    # The 5th try locks immediately: same run, form already disabled.
    assert at.text_input[0].disabled and at.button[0].disabled
    assert "Too many attempts. Try again in" in _text(at)


def test_correct_password_is_refused_while_locked(app):
    at = app
    for _ in range(5):
        at = _enter(at, "nope")
    at = at.run()
    assert at.button[0].disabled  # can't submit at all until the lockout ends
    assert "authenticated" not in at.session_state


def test_missing_secret_shows_setup_error_and_no_form():
    # An empty value counts as "not set up". (With no value at all, AppTest would fall
    # back to the project's real .streamlit/secrets.toml.)
    at = AppTest.from_function(_page, default_timeout=20)
    at.secrets["APP_PASSWORD"] = ""
    at = at.run()
    assert "APP_PASSWORD is missing" in _text(at)
    assert len(at.text_input) == 0


def test_exit_forgets_the_session():
    from unittest.mock import patch

    from ui import login

    state = {"authenticated": True}
    with patch.object(login.st, "session_state", state):
        login.exit_app()
    assert "authenticated" not in state
