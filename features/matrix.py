"""Feature 1: Literature matrix + Feature 4: bilingual EN/BM output (Section 5).
Owner: Person A."""

from __future__ import annotations

import io
import time

import pandas as pd
import streamlit as st

from core.db import get_client, get_pages, insert_paper
from core.llm import chat_json, estimate_tokens
from core.pdf import extract_pages, is_probably_scanned, with_page_markers
from core.text_utils import verify_quote
from features.matrix_schemas import PaperExtraction

FIELDS = ["aim", "method", "sample", "findings", "limitations"]

# Keyword fallback (Section 5 step 3): score pages per field when the paper is over budget.
FIELD_KEYWORDS = {
    "aim": ["aim", "objective", "purpose", "this study", "tujuan"],
    "method": [
        "method",
        "methodology",
        "design",
        "participants",
        "interview",
        "kaedah",
        "disebabkan",
    ],
    "sample": ["sample", "respondents", "participants", "n =", "population", "sampel"],
    "findings": ["finding", "result", "showed that", "indicated that", "dapatan"],
    "limitations": ["limitation", "future research", "further research", "limitasi", "cadangan"],
}

LANGUAGE_LABEL = {"EN": "English", "BM": "Bahasa Melayu"}


class ScannedPdfError(Exception):
    """Raised when an uploaded PDF has no text layer (scanned) and cannot be read."""


def _system_prompt(output_language: str) -> str:
    language = LANGUAGE_LABEL.get(output_language, "English")
    return (
        "You are a rigorous research assistant extracting a literature matrix from a single "
        "academic paper. Rules:\n"
        "1. Use ONLY the paper's text provided. Never invent data.\n"
        "2. For each field (aim, method, sample, findings, limitations): if the paper does not "
        "report it, set value to 'Not reported' and page and quote to null.\n"
        "3. value: a short summary (max ~40 words) written in " + language + ".\n"
        "4. quote: copied VERBATIM from the paper, in the paper's ORIGINAL language — never "
        "translated and never paraphrased. 8 to 40 words.\n"
        "5. page: the page number (from the [PAGE n] markers) where you found the quote.\n"
        "6. Detect the paper's language: EN (English), BM (Bahasa Melayu) or OTHER.\n"
        "7. year and doi: null if not stated."
    )


def _score_pages(pages: dict[int, str], keywords: list[str]) -> list[int]:
    """Pages sorted by keyword hits (most hits first)."""
    from core.text_utils import normalise

    def score(page_no: int) -> int:
        text = normalise(pages[page_no])
        return sum(text.count(normalise(kw)) for kw in keywords)

    return sorted(pages, key=score, reverse=True)


def _select_pages(pages: dict[int, str], budget_tokens: int) -> str:
    """First page plus the top-scoring pages per field, within the token budget."""
    from core.llm import estimate_tokens

    selected = [1]
    used = estimate_tokens(with_page_markers({1: pages[1]}))
    for field in FIELDS:
        for page_no in _score_pages(pages, FIELD_KEYWORDS[field]):
            if page_no in selected:
                continue
            cost = estimate_tokens(with_page_markers({page_no: pages[page_no]}))
            if used + cost > budget_tokens:
                break
            selected.append(page_no)
            used += cost
    return with_page_markers({no: pages[no] for no in sorted(selected)})


def _cell_row(paper_id: str, field: str, cell, output_language: str, pages: dict[int, str]) -> dict:
    """One matrix_cells row, with the quote verified and the page corrected."""
    verified = False
    page = cell.page
    if cell.quote:
        verified, actual = verify_quote(cell.quote, pages, cell.page or 0)
        if verified:
            page = actual
    return {
        "paper_id": paper_id,
        "field": field,
        "value": cell.value,
        "page": page,
        "quote": cell.quote,
        "verified": verified,
        "output_language": output_language,
    }


def process_paper(pdf_bytes: bytes, filename: str, output_language: str) -> str:
    """Full Section 5 pipeline for one PDF. Returns the paper id.

    Raises ScannedPdfError for PDFs without a text layer (the UI shows a friendly
    warning). Re-running a paper replaces its cells."""
    global _start_time
    _start_time = time.time()

    # 1. Extract pages; scanned PDFs are skipped (no OCR).
    pages = extract_pages(pdf_bytes)
    if is_probably_scanned(pages):
        raise ScannedPdfError("This PDF looks scanned (no text layer), so it can't be read yet.")

    # 2. Save the paper and its pages to the DB.
    paper_id = insert_paper(
        {
            "title": filename,  # replaced by the extracted title below
            "filename": filename,
            "source": "uploaded",
            "status": "active",
        }
    )
    _save_pages(paper_id, pages)

    # 4-7. Extract, verify, store, log — against the freshly saved pages.
    _extract_and_store(paper_id, pages, output_language)
    return paper_id


def _extract_and_store(paper_id: str, pages: dict[int, str], output_language: str) -> None:
    """Steps 3-7 for an already-saved paper (used by process_paper and re-runs)."""
    # 3. Whole paper if it fits the budget, otherwise the keyword fallback.
    budget = int(st.secrets["LLM_MAX_INPUT_TOKENS"] * 0.7)
    full_text = with_page_markers(pages)
    source_text = (
        full_text if estimate_tokens(full_text) <= budget else _select_pages(pages, budget)
    )

    # 4-5. Extract with the schema; the system prompt carries every Section 5 rule.
    extraction = chat_json(
        [
            {"role": "system", "content": _system_prompt(output_language)},
            {"role": "user", "content": source_text},
        ],
        PaperExtraction,
    )

    # Update the paper row with the extracted metadata.
    get_client().table("papers").update(
        {
            "title": extraction.title,
            "authors": extraction.authors,
            "year": extraction.year,
            "doi": extraction.doi,
            "language": extraction.paper_language,
        }
    ).eq("id", paper_id).execute()

    # 6. Verify every cell's quote and store the corrected page.
    rows = [
        _cell_row(paper_id, field, getattr(extraction, field), output_language, pages)
        for field in FIELDS
    ]
    _upsert_cells(paper_id, rows)

    # 7. Log the event (evidence of real use).
    _log_extracted(paper_id, rows)


def rerun_paper(paper_id: str, output_language: str) -> None:
    """Re-run the extraction for a paper already in the library (Feature 4: e.g. the
    same paper again in the other output language). Replaces its cells."""
    pages = get_pages(paper_id)
    _extract_and_store(paper_id, pages, output_language)


def _save_pages(paper_id: str, pages: dict[int, str]) -> None:
    """Insert pages for a paper. Prefers D's insert_pages helper when it exists and
    is implemented; falls back to a direct table upsert through get_client()."""
    db = _db_module()
    insert_pages = getattr(db, "insert_pages", None)
    if insert_pages is not None:
        try:
            insert_pages(paper_id, pages)
            return
        except NotImplementedError:
            pass
    get_client().table("pages").upsert(
        [{"paper_id": paper_id, "page_no": no, "text": text} for no, text in pages.items()]
    ).execute()


def _db_module():
    from core import db

    return db


def _upsert_cells(paper_id: str, rows: list[dict]) -> None:
    """Replace a paper's cells (re-running replaces, per Section 5)."""
    client = get_client()
    client.table("matrix_cells").delete().eq("paper_id", paper_id).execute()
    client.table("matrix_cells").upsert(rows).execute()


def _log_extracted(paper_id: str, rows: list[dict]) -> None:
    from core.events import log_event

    log_event(
        "matrix_extracted",
        {
            "paper_id": paper_id,
            "verified_cells": sum(1 for r in rows if r["verified"]),
            "seconds": round(time.time() - _start_time, 2),
        },
    )


_start_time = 0.0


def _fetch_cells() -> tuple[list[dict], list[dict]]:
    """(papers, cells) for all active uploaded papers, via D's client."""
    client = get_client()
    papers = client.table("papers").select("*").eq("status", "active").execute().data or []
    cells = client.table("matrix_cells").select("*").execute().data or []
    return papers, cells


def _format_cell(cell: dict) -> str:
    if not cell or not cell.get("value"):
        return ""
    mark = "✅" if cell.get("verified") else "⚠️"
    page = f" (p. {cell['page']})" if cell.get("page") else ""
    return f"{cell['value']}{page} {mark}"


def get_matrix() -> pd.DataFrame:
    """Wide table: one row per paper, columns Title, Year, Language + the five fields."""
    papers, cells = _fetch_cells()
    by_paper: dict[str, dict] = {}
    for cell in cells:
        by_paper.setdefault(cell["paper_id"], {})[cell["field"]] = cell
    rows = []
    for paper in papers:
        row = {
            "Paper ID": paper["id"],
            "Title": paper.get("title") or "",
            "Year": paper.get("year"),
            "Language": paper.get("language") or "",
        }
        for field in FIELDS:
            row[field.capitalize()] = _format_cell(by_paper.get(paper["id"], {}).get(field))
        rows.append(row)
    return pd.DataFrame(rows)


def export_excel(df: pd.DataFrame) -> bytes:
    """Excel export (openpyxl engine) including page and verified info in the cells."""
    buffer = io.BytesIO()
    df.to_excel(buffer, index=False, engine="openpyxl")
    return buffer.getvalue()


def get_quotes(paper_id: str) -> dict[str, dict]:
    """Per-field {value, page, quote, verified} for the row expander."""
    data = (
        get_client().table("matrix_cells").select("*").eq("paper_id", paper_id).execute().data or []
    )
    return {cell["field"]: cell for cell in data}


def get_suggested() -> list[dict]:
    """Suggested papers (accepted, no PDF yet) for the Library section."""
    client = get_client()
    return (
        client.table("papers")
        .select("*")
        .eq("source", "suggested")
        .eq("status", "accepted")
        .execute()
        .data
        or []
    )
