"""Tests for the "Reset all data" feature [D]: core.db.reset_all_data, features/data_reset.py
and the two-step dialog in ui/tab_settings.py. No real database: every call is faked."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from streamlit.testing.v1 import AppTest

import core.db as db
import features.data_reset as dr
from core.db import DBError

COUNTS = {
    "papers": 12,
    "reference checks": 3,
    "feedback items": 27,
    "Discover runs": 2,
    "questions asked": 41,
    "usage events": 310,
}

# --- core.db.reset_all_data -------------------------------------------------------------


def test_reset_calls_the_database_function(monkeypatch):
    client = MagicMock()
    monkeypatch.setattr(db, "get_client", lambda: client)
    db.reset_all_data()
    client.rpc.assert_called_once_with("reset_all_data")
    client.rpc.return_value.execute.assert_called_once()


def test_missing_function_gives_setup_hint(monkeypatch):
    client = MagicMock()
    client.rpc.return_value.execute.side_effect = RuntimeError(
        "{'code': 'PGRST202', 'message': 'Could not find the function public.reset_all_data'}"
    )
    monkeypatch.setattr(db, "get_client", lambda: client)
    with pytest.raises(DBError, match="run sql/02_d_reset_all_data.sql"):
        db.reset_all_data()


def test_other_database_errors_become_dberror(monkeypatch):
    client = MagicMock()
    client.rpc.return_value.execute.side_effect = RuntimeError("network down")
    monkeypatch.setattr(db, "get_client", lambda: client)
    with pytest.raises(DBError, match="Could not reset the data: network down"):
        db.reset_all_data()


def test_sql_function_keeps_flags_and_clears_every_table():
    from pathlib import Path

    sql = (Path(__file__).parent.parent / "sql" / "02_d_reset_all_data.sql").read_text("utf-8")
    for table in ["pages", "matrix_cells", "papers", "ref_check_items", "ref_check_runs",
                  "feedback_items", "snowball_candidates", "snowball_runs", "qa_log",
                  "events", "cache"]:  # fmt: skip
        assert table in sql
    assert "delete from settings where key not like 'flag\\_%'" in sql
    assert "revoke execute" in sql and "to service_role" in sql


# --- features/data_reset.py ---------------------------------------------------------------


@pytest.fixture
def calls(monkeypatch):
    """Record the order of every side effect of reset_everything."""
    order: list[str] = []
    session = {"authenticated": True, "snowball_results": [1], "ref_check_report": {}}
    monkeypatch.setattr(dr.db, "count_rows", lambda table: 1)
    monkeypatch.setattr(dr.db, "reset_all_data", lambda: order.append("wipe"))
    monkeypatch.setattr(dr.st.cache_data, "clear", lambda: order.append("cache_data"))
    monkeypatch.setattr(dr.st.cache_resource, "clear", lambda: order.append("cache_resource"))
    monkeypatch.setattr(dr.settings, "clear_cache", lambda: order.append("settings_cache"))
    monkeypatch.setattr(dr.st, "session_state", session)
    monkeypatch.setattr(
        dr.events, "log_event", lambda kind, detail: order.append(f"event:{kind}:{detail}")
    )
    return order, session


def test_data_counts_covers_every_area(monkeypatch):
    seen = []
    monkeypatch.setattr(dr.db, "count_rows", lambda table: seen.append(table) or 5)
    counts = dr.data_counts()
    assert list(counts) == list(dr.COUNTED_AREAS)
    assert set(seen) == {"papers", "ref_check_runs", "feedback_items", "snowball_runs",
                         "qa_log", "events"}  # fmt: skip


def test_reset_clears_caches_keeps_sign_in_and_logs_after_the_wipe(calls):
    order, session = calls
    result = dr.reset_everything(COUNTS)
    assert result == COUNTS
    assert order[0] == "wipe"
    assert {"cache_data", "cache_resource", "settings_cache"} <= set(order)
    assert order[-1] == f"event:data_reset:{COUNTS}"  # first event of the clean slate
    assert session == {"authenticated": True}  # still signed in, all other UI state gone


def test_failed_wipe_changes_nothing_else(calls, monkeypatch):
    order, session = calls

    def boom():
        raise DBError("network down")

    monkeypatch.setattr(dr.db, "reset_all_data", boom)
    with pytest.raises(DBError):
        dr.reset_everything(COUNTS)
    assert order == []  # no cache cleared, no event logged
    assert "snowball_results" in session


@pytest.mark.parametrize(
    ("typed", "enabled"),
    [("RESET", True), ("reset", False), ("RESET ", False), ("", False), (None, False)],
)
def test_final_button_needs_exactly_reset(typed, enabled):
    assert dr.final_button_enabled(typed) is enabled


def test_describe_lists_counts():
    assert dr.describe({"papers": 2, "usage events": 9}) == "2 papers · 9 usage events"


# --- the two-step dialog (real Settings code, headless) -----------------------------------


def _danger_zone_page():
    from ui.tab_settings import _danger_zone

    _danger_zone()


@pytest.fixture
def dialog(monkeypatch):
    wiped = []
    monkeypatch.setattr(dr, "data_counts", lambda: dict(COUNTS))
    monkeypatch.setattr(dr, "reset_everything", lambda counts=None: wiped.append(counts))
    at = AppTest.from_function(_danger_zone_page, default_timeout=20).run()
    return at, wiped


def _button(at: AppTest, key: str):
    return next(b for b in at.button if b.key == key)


def test_dialog_needs_two_confirmations(dialog):
    at, wiped = dialog
    at = _button(at, "reset_open").click().run()
    # Confirmation 1: what goes, with counts.
    text = " ".join(m.value for m in at.markdown)
    assert "12 papers" in text and "310 usage events" in text
    at = _button(at, "reset_continue").click().run()
    # Confirmation 2: the final button is locked until RESET is typed exactly.
    assert _button(at, "reset_delete").disabled
    at.text_input(key="reset_confirm_text").input("reset").run()
    assert _button(at, "reset_delete").disabled
    at.text_input(key="reset_confirm_text").input("RESET").run()
    assert not _button(at, "reset_delete").disabled
    assert wiped == []  # nothing deleted until the final click
    _button(at, "reset_delete").click().run()
    assert wiped == [COUNTS]


def test_cancel_deletes_nothing(dialog):
    at, wiped = dialog
    at = _button(at, "reset_open").click().run()
    at = _button(at, "reset_cancel_1").click().run()
    assert wiped == []
    assert not any(b.key == "reset_continue" for b in at.button)  # the dialog closed


def test_reopening_starts_again_at_confirmation_one(dialog):
    at, _wiped = dialog
    at = _button(at, "reset_open").click().run()
    at = _button(at, "reset_continue").click().run()
    at.text_input(key="reset_confirm_text").input("RESET").run()
    at = _button(at, "reset_cancel_2").click().run()
    at = _button(at, "reset_open").click().run()
    assert any(b.key == "reset_continue" for b in at.button)  # back at step 1
    assert not any(b.key == "reset_delete" for b in at.button)
