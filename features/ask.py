"""Feature 6: Ask my library (BM25 retrieval + cited answers). Owner: Person D."""

from __future__ import annotations


def answer_question(question: str) -> dict:
    """Chunk pages of active uploaded papers (split pages > 2500 chars into ~1500-char
    pieces with 200-char overlap), BM25Okapi top 8 chunks, chat_json with the Answer
    schema, verify each claim's quote, log 'question_asked'."""
    raise NotImplementedError("owner: D")
