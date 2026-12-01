"""Feature 1: Literature matrix + Feature 4: bilingual EN/BM output (Section 5).
Owner: Person A."""

from __future__ import annotations

import io
import time

import pandas as pd
import streamlit as st

from core.db import get_client, get_pages, insert_pages, insert_paper
from core.llm import chat_json, estimate_tokens
from core.pdf import extract_pages, is_probably_scanned, with_page_markers
from core.settings import LANGUAGE_LABEL
from core.text_utils import excel_safe, verify_quote
from features.matrix_schemas import PaperExtraction

FIELDS = ["aim", "method", "sample", "findings", "limitations"]
NUMBER_COLUMN = "No."  # 1-based paper number: the matrix index and the summary's [n] citations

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


class ScannedPdfError(Exception):
    """Raised when an uploaded PDF has no text layer (scanned) and cannot be read."""


class DuplicatePaperError(Exception):
    """Raised when the same PDF (same filename and first page) is already in the library."""

    def __init__(self, paper_id: str):
        super().__init__("This PDF is already in your library.")
        self.paper_id = paper_id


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
    warning) and DuplicatePaperError if the same PDF was uploaded before (use
    rerun_paper to re-extract it). If any step after the paper insert fails, the
    paper row is deleted again (its pages cascade), so no empty rows are left."""
    started = time.time()

    # 1. Extract pages; scanned PDFs are skipped (no OCR).
    pages = extract_pages(pdf_bytes)
    if is_probably_scanned(pages):
        raise ScannedPdfError("This PDF looks scanned (no text layer), so it can't be read yet.")

    existing = _find_duplicate(filename, pages)
    if existing is not None:
        raise DuplicatePaperError(existing)

    # 2. Save the paper and its pages to the DB.
    paper_id = insert_paper(
        {
            "title": filename,  # replaced by the extracted title below
            "filename": filename,
            "source": "uploaded",
            "status": "active",
        }
    )
    try:
        insert_pages(paper_id, pages)
        # 4-7. Extract, verify, store, log — against the freshly saved pages.
        _extract_and_store(paper_id, pages, output_language, started)
    except Exception:
        _delete_paper(paper_id)
        raise
    return paper_id


def _find_duplicate(filename: str, pages: dict[int, str]) -> str | None:
    """Id of an uploaded paper with the same filename and the same first page, if any."""
    client = get_client()
    candidates = (
        client.table("papers")
        .select("id")
        .eq("filename", filename)
        .eq("source", "uploaded")
        .execute()
        .data
        or []
    )
    first_page = (pages.get(min(pages)) if pages else "") or ""
    for row in candidates:
        stored = (
            client.table("pages")
            .select("text")
            .eq("paper_id", row["id"])
            .eq("page_no", min(pages))
            .execute()
            .data
            or []
        )
        if stored and (stored[0].get("text") or "") == first_page:
            return str(row["id"])
    return None


def _delete_paper(paper_id: str) -> None:
    """Best-effort rollback of a half-saved paper (pages/cells cascade)."""
    try:
        get_client().table("papers").delete().eq("id", paper_id).execute()
    except Exception:  # noqa: BLE001 — the original error is the one to show
        pass


def _extract_and_store(
    paper_id: str, pages: dict[int, str], output_language: str, started: float
) -> None:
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
    _upsert_cells(rows)

    # 7. Log the event (evidence of real use).
    _log_extracted(paper_id, rows, started)


def rerun_paper(paper_id: str, output_language: str) -> None:
    """Re-run the extraction for a paper already in the library (Feature 4: e.g. the
    same paper again in the other output language). Replaces its cells."""
    started = time.time()
    pages = get_pages(paper_id)
    if not pages:
        raise ValueError("This paper has no stored pages to re-extract.")
    _extract_and_store(paper_id, pages, output_language, started)


def _upsert_cells(rows: list[dict]) -> None:
    """Replace a paper's cells in one statement (primary key paper_id+field), so a
    failed write never leaves the paper without its previous cells."""
    get_client().table("matrix_cells").upsert(rows, on_conflict="paper_id,field").execute()


def _log_extracted(paper_id: str, rows: list[dict], started: float) -> None:
    from core.events import log_event

    log_event(
        "matrix_extracted",
        {
            "paper_id": paper_id,
            "verified_cells": sum(1 for r in rows if r["verified"]),
            "seconds": round(time.time() - started, 2),
        },
    )


def _fetch_cells() -> tuple[list[dict], list[dict]]:
    """(papers, cells) for all active papers, via D's client (cells of those papers only).

    Papers come oldest first, so each paper keeps the same number across reloads."""
    client = get_client()
    papers = (
        client.table("papers").select("*").eq("status", "active").order("created_at").execute().data
        or []
    )
    ids = [paper["id"] for paper in papers]
    if not ids:
        return papers, []
    cells = client.table("matrix_cells").select("*").in_("paper_id", ids).execute().data or []
    return papers, cells


def _format_cell(cell: dict) -> str:
    if not cell or not cell.get("value"):
        return ""
    mark = "✅" if cell.get("verified") else "⚠️"
    page = f" (p. {cell['page']})" if cell.get("page") else ""
    return f"{cell['value']}{page} {mark}"


def get_matrix() -> pd.DataFrame:
    """Wide table: one row per paper, columns Title, Year, Language + the five fields."""
    return get_matrix_with_cells()[0]


def get_matrix_with_cells() -> tuple[pd.DataFrame, dict[str, dict[str, dict]]]:
    """The matrix table plus {paper_id: {field: cell}}, from one pair of queries
    (the Library tab's quote expanders reuse the cells instead of re-querying).

    Rows are numbered from 1 in upload order (index "No."). Filtering keeps the
    numbers, so "[3]" in the library summary always means row 3."""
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
    return pd.DataFrame(rows, index=pd.RangeIndex(1, len(rows) + 1, name=NUMBER_COLUMN)), by_paper


def export_excel(df: pd.DataFrame) -> bytes:
    """Excel export (openpyxl engine) including page and verified info in the cells.
    Text that would start a formula (=, +, -, @) is neutralised."""
    buffer = io.BytesIO()
    df.map(excel_safe).to_excel(buffer, index=False, engine="openpyxl")
    return buffer.getvalue()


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
