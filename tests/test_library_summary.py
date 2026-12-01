"""Tests for features/library_summary.py. chat_json is mocked: no LLM, no database."""

from __future__ import annotations

import pandas as pd
import pytest

import features.library_summary as ls
from features.library_summary import (
    LibrarySummary,
    PaperEntry,
    Theme,
    build_messages,
    entries_from_matrix,
    summarise_library,
)


def _matrix():
    df = pd.DataFrame(
        [
            {"Paper ID": "a", "Title": "Teacher beliefs", "Year": 2020},
            {"Paper ID": "b", "Title": "Kajian persepsi guru", "Year": None},
        ],
        index=pd.RangeIndex(1, 3, name="No."),
    )
    cells = {
        "a": {
            "aim": {"value": "To explore beliefs."},
            "sample": {"value": "Not reported"},
            "findings": {"value": "Beliefs shaped practice."},
        },
        "b": {"method": {"value": "Temu bual."}},
    }
    return df, cells


ENTRIES = (
    PaperEntry(1, "Teacher beliefs", 2020, (("aim", "To explore beliefs."),)),
    PaperEntry(2, "Kajian persepsi guru", None, (("method", "Temu bual."),)),
)


def test_entries_follow_table_numbers_and_skip_not_reported():
    entries = entries_from_matrix(*_matrix())
    assert [e.number for e in entries] == [1, 2]
    assert entries[0].fields == (
        ("aim", "To explore beliefs."),
        ("findings", "Beliefs shaped practice."),
    )
    assert entries[1].year is None
    hash(entries)  # hashable, so the UI can cache on it


def test_prompt_numbers_papers_and_names_the_language():
    messages = build_messages(ENTRIES, "Bahasa Melayu")
    assert "Bahasa Melayu" in messages[0]["content"]
    user = messages[1]["content"]
    assert "[1] Teacher beliefs (2020) — Aim: To explore beliefs." in user
    assert "[2] Kajian persepsi guru (n.d.) — Method: Temu bual." in user
    assert build_messages(ENTRIES, "Bahasa Melayu") == messages  # same input -> cache hit


def test_over_budget_library_is_shortened(monkeypatch):
    long_entry = (PaperEntry(1, "Long", 2020, (("findings", "x" * 5000),)),)
    monkeypatch.setattr(ls, "_max_input_tokens", lambda: 100)
    user = build_messages(long_entry, "English")[1]["content"]
    assert "x" * ls.FIELD_CHAR_LIMIT in user and "x" * (ls.FIELD_CHAR_LIMIT + 1) not in user


def test_invalid_citations_are_removed(monkeypatch):
    reply = LibrarySummary(
        overview="Both study teachers [1, 9]. One is invented [7].",
        themes=[Theme(heading="Beliefs", text="See [2] and [5].", papers=[2, 5, 1, 2])],
        gaps=["Small samples [3].", "  "],
    )
    monkeypatch.setattr(ls, "chat_json", lambda messages, schema: reply)
    summary = summarise_library(ENTRIES, "English")
    assert summary.overview == "Both study teachers [1]. One is invented."
    assert summary.themes[0].text == "See [2] and."
    assert summary.themes[0].papers == [1, 2]
    assert summary.gaps == ["Small samples."]


def test_empty_library_makes_no_llm_call(monkeypatch):
    def boom(*_a, **_k):
        raise AssertionError("chat_json must not be called")

    monkeypatch.setattr(ls, "chat_json", boom)
    assert summarise_library((), "English") is None


def test_llm_failure_returns_none(monkeypatch):
    def fail(*_a, **_k):
        raise RuntimeError("LLM down")

    monkeypatch.setattr(ls, "chat_json", fail)
    assert summarise_library(ENTRIES, "English") is None


@pytest.mark.parametrize("language", ["English", "Bahasa Melayu"])
def test_summary_uses_the_given_language(monkeypatch, language):
    seen = {}

    def fake(messages, schema):
        seen["system"] = messages[0]["content"]
        return LibrarySummary(overview="ok")

    monkeypatch.setattr(ls, "chat_json", fake)
    summarise_library(ENTRIES, language)
    assert language in seen["system"]
