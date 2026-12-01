"""Feature 6: Ask my library (BM25 retrieval + cited answers). Owner: Person D.

Chunking, retrieval and answer verification per SPEC Section 10. The web
section (Section 10b) lives in the tab; it is clearly separated from the
library answer and can never be mixed into it.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

import streamlit as st
from rank_bm25 import BM25Okapi

from core import events
from core.db import get_client, get_pages, list_papers
from core.llm import chat_json
from core.text_utils import normalise, verify_quote
from features.ask_schemas import Answer

CHUNK_SIZE = 1500
CHUNK_OVERLAP = 200
LONG_PAGE = 2500
TOP_K = 8

_INSUFFICIENT_MESSAGE = "Your library doesn't seem to cover this."


@dataclass
class Chunk:
    paper_id: str
    page_no: int
    title: str
    year: int | None
    text: str


def chunk_pages(pages: dict[int, str]) -> list[tuple[int, str]]:
    """Split {page_no: text} into (page_no, chunk_text) pieces.

    Pages up to LONG_PAGE chars stay whole; longer pages are split into
    ~CHUNK_SIZE-char pieces with CHUNK_OVERLAP characters of overlap.
    """
    chunks: list[tuple[int, str]] = []
    for page_no in sorted(pages):
        text = pages[page_no] or ""
        if len(text) <= LONG_PAGE:
            if text.strip():
                chunks.append((page_no, text))
            continue
        step = CHUNK_SIZE - CHUNK_OVERLAP
        start = 0
        while start < len(text):
            piece = text[start : start + CHUNK_SIZE]
            if piece.strip():
                chunks.append((page_no, piece))
            if start + CHUNK_SIZE >= len(text):
                break
            start += step
    return chunks


def _tokenise(text: str) -> list[str]:
    return normalise(text).split()


@st.cache_resource(show_spinner=False)
def build_index(_paper_count: int) -> tuple[list[Chunk], BM25Okapi]:
    """BM25 index over all chunks of active papers.

    Cached with st.cache_resource; keyed on the paper count so it is rebuilt
    when papers change. _paper_count is only the cache key.
    """
    chunks: list[Chunk] = []
    for paper in list_papers(status="active"):
        pages = get_pages(paper["id"])
        for page_no, text in chunk_pages(pages):
            chunks.append(
                Chunk(
                    paper_id=paper["id"],
                    page_no=page_no,
                    title=paper.get("title") or "Untitled",
                    year=paper.get("year"),
                    text=text,
                )
            )
    corpus = [_tokenise(c.text) for c in chunks]
    if not corpus:
        return [], BM25Okapi([["empty"]])
    return chunks, BM25Okapi(corpus)


def retrieve(question: str, top_k: int = TOP_K) -> list[Chunk]:
    """Return the top_k chunks matching the question (empty list if no papers)."""
    chunks, bm25 = build_index(len(list_papers(status="active")))
    if not chunks:
        return []
    scores = bm25.get_scores(_tokenise(question))
    ranked = sorted(range(len(chunks)), key=lambda i: scores[i], reverse=True)[:top_k]
    return [chunks[i] for i in ranked]


def _system_prompt() -> str:
    return (
        "You answer questions about the user's own research papers, using ONLY "
        "the numbered sources given. For every claim, cite the source id like "
        "[S1] in the answer text, and provide a quote copied VERBATIM from that "
        "source (never paraphrased or translated). If the sources do not answer "
        "the question, set insufficient=true and leave claims empty. Never "
        "invent information. Write the answer in the output language set by the "
        "user."
    )


def _sources_block(sources: list[Chunk]) -> str:
    lines = []
    for i, source in enumerate(sources, start=1):
        lines.append(
            f"[S{i}] ({source.title}, {source.year or 'n.d.'}, p. {source.page_no}) {source.text}"
        )
    return "\n\n".join(lines)


_CITATION_RE = re.compile(r"\[S(\d+)\]")


def replace_citations(answer_text: str, sources: list[Chunk]) -> str:
    """Replace [S1] with [Author Year, p. N] for display."""

    def _sub(match: re.Match[str]) -> str:
        idx = int(match.group(1)) - 1
        if 0 <= idx < len(sources):
            source = sources[idx]
            year = str(source.year) if source.year else "n.d."
            return f"[{source.title} {year}, p. {source.page_no}]"
        return match.group(0)

    return _CITATION_RE.sub(_sub, answer_text)


def _verify_claims(answer: Answer, sources: list[Chunk]) -> list[dict]:
    """Verify each claim's quote against its source page."""
    checked: list[dict] = []
    for claim in answer.claims:
        idx = int(claim.source_id.removeprefix("S")) - 1 if claim.source_id.startswith("S") else -1
        source = sources[idx] if 0 <= idx < len(sources) else None
        if source is None:
            checked.append({**claim.model_dump(), "verified": False, "page": None})
            continue
        verified, actual = verify_quote(claim.quote, {source.page_no: source.text}, source.page_no)
        checked.append(
            {
                **claim.model_dump(),
                "verified": verified,
                "page": actual if actual is not None else source.page_no,
            }
        )
    return checked


def answer_question(question: str) -> dict:
    """Answer a question from the library.

    Returns {answer (with [S1] replaced by [Author Year, p. N]), insufficient,
    sources: [{label, title, year, page, text, verified}], question}. Also
    saves to qa_log and logs 'question_asked'.
    """
    sources = retrieve(question)
    if not sources:
        events.log_event("question_asked", {"insufficient": True, "reason": "no_papers"})
        return {
            "answer": _INSUFFICIENT_MESSAGE,
            "insufficient": True,
            "sources": [],
            "question": question,
        }

    answer = chat_json(
        [
            {"role": "system", "content": _system_prompt()},
            {
                "role": "user",
                "content": f"Question: {question}\n\nSources:\n{_sources_block(sources)}",
            },
        ],
        Answer,
    )
    if answer.insufficient:
        events.log_event("question_asked", {"insufficient": True, "n_sources": len(sources)})
        return {
            "answer": _INSUFFICIENT_MESSAGE,
            "insufficient": True,
            "sources": [],
            "question": question,
        }

    checked = _verify_claims(answer, sources)
    display = replace_citations(answer.answer, sources)
    result = {
        "answer": display,
        "insufficient": False,
        "sources": [
            {
                "label": f"[S{i}]",
                "title": source.title,
                "year": source.year,
                "page": item["page"],
                "text": source.text,
                "quote": item["quote"],
                "verified": item["verified"],
            }
            for i, (source, item) in enumerate(zip(sources, checked), start=1)
        ],
        "question": question,
    }
    _save_qa(result)
    events.log_event(
        "question_asked",
        {
            "insufficient": False,
            "n_sources": len(sources),
            "n_verified": sum(1 for s in result["sources"] if s["verified"]),
        },
    )
    return result


def _save_qa(result: dict) -> None:
    try:
        get_client().table("qa_log").insert(
            {
                "question": result["question"],
                "answer": result["answer"],
                "citations": json.dumps(result["sources"], ensure_ascii=False, default=str),
            }
        ).execute()
    except Exception as exc:  # noqa: BLE001 — saving must not break the answer
        print(f"[ask] qa_log insert failed: {exc}")
