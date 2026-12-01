"""Tests for Feature 3 (feedback tracker) [D].

Mocked chat_json and mocked Supabase — no network calls (SPEC Section 12).
"""

from __future__ import annotations

import pytest
from pydantic import BaseModel, ConfigDict

import core.settings as settings
import features.feedback as feedback
from features.feedback_schemas import FeedbackItem, FeedbackList

TEXT = (
    "Hi, good progress this week. "
    "Chapter 2 needs more recent sources. "
    "Also fix the APA formatting in chapter 3."
)


class Saved(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chapter: str
    comment: str
    action: str
    verified: bool
    done: bool


def fake_llm_items(*comments_chapters: tuple[str, str]) -> FeedbackList:
    return FeedbackList(
        items=[
            FeedbackItem(chapter=ch, comment=comment, action="do it")
            for comment, ch in comments_chapters
        ]
    )


@pytest.fixture
def env(monkeypatch):
    """Patch settings, chat_json, db writes and event logging."""
    saved: list[dict] = []
    event_log: list[tuple[str, dict]] = []
    # verify_quote is Person A's contract and may still be a stub: mock it with
    # the real rule (partial_ratio >= 90 on normalised text), and mock
    # normalise with a simple lowercase + whitespace collapse.
    from rapidfuzz.fuzz import partial_ratio

    monkeypatch.setattr(
        feedback,
        "verify_quote",
        lambda quote, pages, claimed: (
            (True, claimed)
            if len(quote.split()) >= 5
            and partial_ratio(
                " ".join(quote.lower().split()),
                " ".join(pages[claimed].lower().split()),
            )
            >= 90
            else (False, None)
        ),
    )
    monkeypatch.setattr(
        settings,
        "get_setting",
        lambda key, default=None: (
            "1 Introduction; 2 Literature Review; 3 Methodology" if key == "chapters" else default
        ),
    )
    monkeypatch.setattr(feedback.settings, "get_setting", settings.get_setting)
    monkeypatch.setattr(
        feedback, "upsert_rows", lambda table, rows, on_conflict=None: saved.extend(rows)
    )
    monkeypatch.setattr(feedback, "select_rows", lambda table, **kw: [dict(r) for r in saved])

    def fake_update_rows(table, values, **filters):
        matched = [r for r in saved if all(r.get(k) == v for k, v in filters.items())]
        for row in matched:
            row.update(values)
        return matched

    monkeypatch.setattr(feedback, "update_rows", fake_update_rows)
    monkeypatch.setattr(feedback.events, "log_event", lambda t, d: event_log.append((t, d)))
    return {"saved": saved, "events": event_log}


def test_extract_saves_items(env, monkeypatch):
    monkeypatch.setattr(
        feedback,
        "chat_json",
        lambda *a, **k: fake_llm_items(
            ("Chapter 2 needs more recent sources", "2 Literature Review")
        ),
    )
    items = feedback.extract_feedback(TEXT)
    assert len(items) == 1
    assert env["saved"] == items
    assert items[0]["chapter"] == "2 Literature Review"
    assert items[0]["verified"] is True
    assert items[0]["done"] is False


def test_extract_verbatim_comment_is_verified(env, monkeypatch):
    monkeypatch.setattr(
        feedback,
        "chat_json",
        lambda *a, **k: fake_llm_items(
            ("Also fix the APA formatting in chapter 3", "3 Methodology")
        ),
    )
    items = feedback.extract_feedback(TEXT)
    assert items[0]["verified"] is True


def test_short_comment_under_5_words_never_verified(env, monkeypatch):
    monkeypatch.setattr(
        feedback,
        "chat_json",
        lambda *a, **k: fake_llm_items(("fix the APA formatting", "3 Methodology")),
    )
    items = feedback.extract_feedback(TEXT)
    assert items[0]["verified"] is False


def test_invented_comment_marked_unverified(env, monkeypatch):
    monkeypatch.setattr(
        feedback,
        "chat_json",
        lambda *a, **k: fake_llm_items(("The methodology is entirely made up nonsense", "General")),
    )
    items = feedback.extract_feedback(TEXT)
    assert items[0]["verified"] is False


def test_unknown_chapter_becomes_general(env, monkeypatch):
    monkeypatch.setattr(
        feedback,
        "chat_json",
        lambda *a, **k: fake_llm_items(("Chapter 2 needs more recent sources", "Chapter Nine")),
    )
    items = feedback.extract_feedback(TEXT)
    assert items[0]["chapter"] == "General"


def test_extract_logs_event(env, monkeypatch):
    monkeypatch.setattr(
        feedback,
        "chat_json",
        lambda *a, **k: fake_llm_items(
            ("Chapter 2 needs more recent sources", "2 Literature Review")
        ),
    )
    feedback.extract_feedback(TEXT)
    assert ("feedback_extracted", {"n_items": 1, "n_verified": 1}) in env["events"]


def test_extract_no_items_saves_nothing_but_logs(env, monkeypatch):
    monkeypatch.setattr(feedback, "chat_json", lambda *a, **k: FeedbackList(items=[]))
    assert feedback.extract_feedback(TEXT) == []
    assert env["saved"] == []
    assert env["events"][0][0] == "feedback_extracted"


def test_set_done_updates_row_and_logs(env, monkeypatch):
    monkeypatch.setattr(
        feedback,
        "chat_json",
        lambda *a, **k: fake_llm_items(
            ("Chapter 2 needs more recent sources", "2 Literature Review")
        ),
    )
    feedback.extract_feedback(TEXT)
    saved = env["saved"][0]
    saved["id"] = "item-1"

    feedback.set_done("item-1", True)
    done_rows = [c for c in env["saved"] if c.get("id") == "item-1" and c.get("done")]
    assert done_rows and done_rows[0]["done_at"]
    assert ("feedback_done", {"item_id": "item-1", "done": True}) in env["events"]


def test_list_items_filter_open_done_all(env, monkeypatch):
    env["saved"].extend(
        [
            {"id": "a", "done": False, "created_at": "2026-01-01"},
            {"id": "b", "done": True, "created_at": "2026-01-02"},
        ]
    )
    assert [i["id"] for i in feedback.list_items("open")] == ["a"]
    assert [i["id"] for i in feedback.list_items("done")] == ["b"]
    assert {i["id"] for i in feedback.list_items("all")} == {"a", "b"}


def test_add_item(env):
    feedback.add_item("1 Introduction", "check margins", "fix margins")
    assert env["saved"][0]["verified"] is True


def test_schemas_shape():
    assert issubclass(FeedbackItem, BaseModel)
    assert issubclass(FeedbackList, BaseModel)
    item = FeedbackItem(chapter="General", comment="c", action="a")
    assert item.chapter == "General"


def test_undo_clears_done_at_and_never_inserts(env, monkeypatch):
    env["saved"].append({"id": "item-1", "done": True, "done_at": "2026-01-01"})
    feedback.set_done("item-1", False)
    assert env["saved"] == [{"id": "item-1", "done": False, "done_at": None}]
    feedback.set_done("deleted-item", True)  # stale checkbox: no new row appears
    assert len(env["saved"]) == 1


def test_prompt_states_the_output_language(env, monkeypatch):
    seen = {}

    def fake_chat_json(messages, schema):
        seen["system"] = messages[0]["content"]
        return FeedbackList(items=[])

    monkeypatch.setattr(feedback, "chat_json", fake_chat_json)
    monkeypatch.setattr(feedback.settings, "output_language", lambda: "Bahasa Melayu")
    feedback.extract_feedback(TEXT)
    assert "Bahasa Melayu" in seen["system"]
