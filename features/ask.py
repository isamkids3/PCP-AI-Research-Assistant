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

from core import events, settings
from core.db import get_client, get_pages_for, list_papers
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


def _library_signature(papers: list[dict]) -> tuple:
    """Cache key for the index: changes whenever a paper is added, removed or renamed."""
    return tuple(sorted((str(p["id"]), p.get("title") or "", p.get("year")) for p in papers))


@st.cache_resource(show_spinner=False)
def build_index(_signature: tuple) -> tuple[list[Chunk], BM25Okapi]:
    """BM25 index over all chunks of active papers.

    Cached with st.cache_resource and keyed on the library signature (ids, titles,
    years), so it is rebuilt when papers change — not just when their count does.
    Pages for all papers come from one paged query (no per-paper round trip).
    """
    chunks: list[Chunk] = []
    papers = list_papers(status="active")
    pages_by_paper = get_pages_for([str(p["id"]) for p in papers])
    for paper in papers:
        pages = pages_by_paper.get(str(paper["id"]), {})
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
    chunks, bm25 = build_index(_library_signature(list_papers(status="active")))
    if not chunks:
        return []
    scores = bm25.get_scores(_tokenise(question))
    ranked = sorted(range(len(chunks)), key=lambda i: scores[i], reverse=True)[:top_k]
    return [chunks[i] for i in ranked]


def _system_prompt(language: str) -> str:
    return (
        "You answer questions about the user's own research papers, using ONLY "
        "the numbered sources given. For every claim, cite the source id like "
        "[S1] in the answer text, set source_id to that id (e.g. \"S1\"), and provide "
        "a quote copied VERBATIM from that source (never paraphrased or translated). "
        "If the sources do not answer the question, set insufficient=true and leave "
        "claims empty. Never invent information. Write the answer text in "
        f"{language}; quotes stay in the source's original language."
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


_SOURCE_ID_RE = re.compile(r"^\[?\s*S(\d+)\s*\]?$", re.IGNORECASE)


def _source_index(source_id: str) -> int | None:
    """0-based index for a source id like 'S3', '[S3]' or 's3'; None if unparseable."""
    match = _SOURCE_ID_RE.match((source_id or "").strip())
    if not match:
        return None
    idx = int(match.group(1)) - 1
    return idx if idx >= 0 else None


def _verify_claims(answer: Answer, sources: list[Chunk]) -> list[dict]:
    """Verify each claim's quote against the source it cites.

    Each result carries `source_index` (0-based, or None when the claim cites a
    source that does not exist), so callers pair claims with the RIGHT source."""
    checked: list[dict] = []
    for claim in answer.claims:
        idx = _source_index(claim.source_id)
        source = sources[idx] if idx is not None and idx < len(sources) else None
        if source is None:
            checked.append(
                {**claim.model_dump(), "verified": False, "page": None, "source_index": None}
            )
            continue
        verified, actual = verify_quote(claim.quote, {source.page_no: source.text}, source.page_no)
        checked.append(
            {
                **claim.model_dump(),
                "verified": verified,
                "page": actual if actual is not None else source.page_no,
                "source_index": idx,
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
            {"role": "system", "content": _system_prompt(settings.output_language())},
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
        # One entry per claim, shown under the source that claim actually cites
        # (claims citing a non-existent source are dropped: nothing to show them under).
        "sources": [
            {
                "label": f"[S{item['source_index'] + 1}]",
                "title": sources[item["source_index"]].title,
                "year": sources[item["source_index"]].year,
                "page": item["page"],
                "text": sources[item["source_index"]].text,
                "quote": item["quote"],
                "verified": item["verified"],
            }
            for item in checked
            if item["source_index"] is not None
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
                # jsonb column: store the list itself, not a JSON string of it.
                "citations": json.loads(
                    json.dumps(result["sources"], ensure_ascii=False, default=str)
                ),
            }
        ).execute()
    except Exception as exc:  # noqa: BLE001 — saving must not break the answer
        print(f"[ask] qa_log insert failed: {exc}")
