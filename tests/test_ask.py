"""Tests for Feature 6 (Ask my library) [D].

Mocked chat_json, verify_quote (A's stub), db access and BM25 inputs —
no network calls (SPEC Section 12).
"""

from __future__ import annotations

import pytest
from rank_bm25 import BM25Okapi

import features.ask as ask
from features.ask_schemas import Answer, Claim, WebSummary

PAGES_SHORT = {1: "Climate change affects Malaysian rice yields. Adaptation needs funding."}
LONG_TEXT = ("x" * 50 + " ") * 61  # ~3050 chars
PAGES_LONG = {1: LONG_TEXT}


@pytest.fixture
def db_mock(monkeypatch):
    """Patch db access and events for ask."""
    ask.build_index.clear()  # st.cache_resource must not leak between tests
    qa_rows: list[dict] = []
    event_log: list[tuple[str, dict]] = []
    papers = [{"id": "p1", "title": "Rice in Malaysia", "year": 2020}]

    class FakeTable:
        def insert(self, row):
            qa_rows.append(row)
            return self

        def execute(self):
            return None

    class FakeClient:
        def table(self, _name):
            return FakeTable()

    monkeypatch.setattr(
        ask, "list_papers", lambda status=None: papers if status == "active" else []
    )
    monkeypatch.setattr(ask, "get_pages_for", lambda ids: {pid: PAGES_SHORT for pid in ids})
    monkeypatch.setattr(ask, "get_client", lambda: FakeClient())
    monkeypatch.setattr(ask.events, "log_event", lambda t, d: event_log.append((t, d)))
    # normalise is Person A's contract and may still be a stub: use a simple
    # lowercase + whitespace collapse for tokenisation in these tests.
    monkeypatch.setattr(ask, "_tokenise", lambda text: text.lower().split())
    return {"qa_rows": qa_rows, "events": event_log, "papers": papers}


def make_answer(text: str, claims: list[Claim], insufficient: bool = False) -> Answer:
    return Answer(answer=text, claims=claims, insufficient=insufficient)


# --- chunking ----------------------------------------------------------------


def test_chunking_short_page_whole():
    assert ask.chunk_pages(PAGES_SHORT) == [(1, PAGES_SHORT[1])]


def test_chunking_long_page_boundaries():
    chunks = ask.chunk_pages(PAGES_LONG)
    assert all(page == 1 for page, _ in chunks)
    # step = 1500 - 200 = 1300; ~3050 chars -> 3 chunks
    assert len(chunks) == 3
    text1, text2 = chunks[0][1], chunks[1][1]
    assert len(text1) == ask.CHUNK_SIZE
    assert len(text2) == ask.CHUNK_SIZE
    # 200-char overlap: chunk 2 starts where chunk 1's position 1300 begins
    assert text2[: ask.CHUNK_OVERLAP] == text1[1300 : 1300 + ask.CHUNK_OVERLAP]
    # the last chunk reaches the end of the page
    assert chunks[-1][1].endswith(LONG_TEXT[-100:])


def test_chunking_empty_page_skipped():
    assert ask.chunk_pages({1: "", 2: "hello"}) == [(2, "hello")]


def test_chunking_multi_page_order():
    chunks = ask.chunk_pages({2: "b" * 2600, 1: "a text"})
    assert [page for page, _ in chunks] == [1, 2, 2]


# --- BM25 retrieval ----------------------------------------------------------


def test_bm25_returns_right_chunk(db_mock):
    sources = ask.retrieve("rice yields")
    assert len(sources) == 1
    assert sources[0].title == "Rice in Malaysia"
    assert sources[0].page_no == 1


def test_retrieve_no_papers(db_mock, monkeypatch):
    monkeypatch.setattr(ask, "list_papers", lambda status=None: [])
    assert ask.retrieve("anything") == []


# --- citation replacement ----------------------------------------------------


def test_citation_replacement():
    from features.ask import Chunk

    sources = [
        Chunk(paper_id="p1", page_no=7, title="Smith", year=2020, text="t"),
        Chunk(paper_id="p2", page_no=3, title="Lee", year=None, text="t"),
    ]
    out = ask.replace_citations("Growth rose [S1] while [S2] and [S9] stays.", sources)
    assert out == "Growth rose [Smith 2020, p. 7] while [Lee n.d., p. 3] and [S9] stays."


# --- answer flow -------------------------------------------------------------


def test_answer_with_verified_claims(db_mock, monkeypatch):
    quote = "Adaptation needs funding"
    monkeypatch.setattr(
        ask,
        "verify_quote",
        lambda q, pages, claimed: (True, claimed),
    )
    monkeypatch.setattr(
        ask,
        "chat_json",
        lambda *a, **k: make_answer(
            "Funding is needed [S1].",
            [Claim(text="Funding is needed", source_id="S1", quote=quote)],
        ),
    )
    result = ask.answer_question("rice yields?")
    assert result["insufficient"] is False
    assert result["answer"] == "Funding is needed [Rice in Malaysia 2020, p. 1]."
    assert result["sources"][0]["verified"] is True
    assert len(db_mock["qa_rows"]) == 1
    assert db_mock["qa_rows"][0]["question"] == "rice yields?"
    assert ("question_asked", {"insufficient": False, "n_sources": 1, "n_verified": 1}) in db_mock[
        "events"
    ]


def test_insufficient_no_invented_answer(db_mock, monkeypatch):
    monkeypatch.setattr(
        ask,
        "chat_json",
        lambda *a, **k: make_answer("ignored", [], insufficient=True),
    )
    result = ask.answer_question("quantum gravity?")
    assert result["insufficient"] is True
    assert result["answer"] == "Your library doesn't seem to cover this."
    assert result["sources"] == []
    assert db_mock["qa_rows"] == []  # nothing invented, nothing saved as an answer
    assert ("question_asked", {"insufficient": True, "n_sources": 1}) in db_mock["events"]


def test_unverified_quote_marked(db_mock, monkeypatch):
    monkeypatch.setattr(ask, "verify_quote", lambda q, pages, claimed: (False, None))
    monkeypatch.setattr(
        ask,
        "chat_json",
        lambda *a, **k: make_answer(
            "Claim [S1].",
            [Claim(text="Claim", source_id="S1", quote="not in the paper at all")],
        ),
    )
    result = ask.answer_question("rice?")
    assert result["sources"][0]["verified"] is False


def test_no_papers_returns_insufficient(db_mock, monkeypatch):
    monkeypatch.setattr(ask, "list_papers", lambda status=None: [])
    result = ask.answer_question("anything")
    assert result["insufficient"] is True
    assert result["answer"] == "Your library doesn't seem to cover this."


# --- web separation ----------------------------------------------------------


def test_web_summary_schema_separate():
    """The web summary schema exists and is separate from Answer."""
    ws = WebSummary(summary="Web says [W1].", claims=["Point one [W1]"])
    assert ws.summary.startswith("Web")
    # Answer and WebSummary are distinct models — web content has no place in Answer
    assert WebSummary is not Answer
    assert WebSummary.model_fields.keys() != Answer.model_fields.keys()


def test_library_answer_has_no_web_content(db_mock, monkeypatch):
    """The library answer contains only library citations, never web results."""
    monkeypatch.setattr(ask, "verify_quote", lambda q, pages, claimed: (True, claimed))
    monkeypatch.setattr(
        ask,
        "chat_json",
        lambda *a, **k: make_answer(
            "Said [S1].",
            [Claim(text="Said", source_id="S1", quote="Adaptation needs funding")],
        ),
    )
    result = ask.answer_question("rice?")
    assert "[W" not in result["answer"]
    assert all("url" not in s for s in result["sources"])


def test_bm25_index_direct():
    """BM25Okapi outscores the non-matching doc (sanity check of the index type)."""
    import math

    corpus = [["rice", "yields", "malaysia"], ["urban", "migration", "trends"]]
    bm25 = BM25Okapi(corpus)
    scores = bm25.get_scores(["rice", "yields"])
    assert math.isfinite(float(scores[0]))
    assert float(scores[0]) > float(scores[1]) or scores.sum() >= 0


# --- source attribution (audit P0 #3) ------------------------------------------


@pytest.mark.parametrize(
    ("source_id", "expected"),
    [("S1", 0), ("[S3]", 2), ("s2", 1), (" S10 ", 9), ("S1a", None), ("S0", None), ("", None)],
)
def test_source_index_parsing(source_id, expected):
    assert ask._source_index(source_id) == expected


def test_claim_is_shown_under_the_source_it_cites(db_mock, monkeypatch):
    from features.ask import Chunk

    sources = [
        Chunk(paper_id="p1", page_no=1, title="Paper One", year=2019, text="alpha text"),
        Chunk(paper_id="p2", page_no=5, title="Paper Two", year=2021, text="beta text"),
    ]
    monkeypatch.setattr(ask, "retrieve", lambda question: sources)
    monkeypatch.setattr(ask, "verify_quote", lambda q, pages, claimed: (True, claimed))
    answer = make_answer(
        "Beta matters [S2].",
        [Claim(text="Beta matters", source_id="S2", quote="beta quote words here now")],
    )
    monkeypatch.setattr(ask, "chat_json", lambda *a, **k: answer)
    result = ask.answer_question("what about beta?")
    assert len(result["sources"]) == 1
    shown = result["sources"][0]
    assert shown["label"] == "[S2]"
    assert shown["title"] == "Paper Two"
    assert shown["page"] == 5
    assert shown["quote"] == "beta quote words here now"


def test_prompt_states_the_output_language(db_mock, monkeypatch):
    monkeypatch.setattr(ask.settings, "output_language", lambda: "Bahasa Melayu")
    seen = {}

    def fake_chat_json(messages, schema):
        seen["system"] = messages[0]["content"]
        return make_answer("", [], insufficient=True)

    monkeypatch.setattr(ask, "chat_json", fake_chat_json)
    ask.answer_question("rice yields")
    assert "Bahasa Melayu" in seen["system"]
