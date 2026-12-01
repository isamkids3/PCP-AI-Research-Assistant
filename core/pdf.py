"""PDF text extraction via PyMuPDF (Section 4.3). Owner: Person A. No OCR — if a
PDF has no text layer we say so and skip it."""

from __future__ import annotations

import pymupdf

SCANNED_PAGE_CHARS = 50  # a page with fewer characters than this has no text layer


def extract_pages(pdf_bytes: bytes) -> dict[int, str]:
    """Extract text per page with 1-indexed page numbers (page.get_text("text"))."""
    pages: dict[int, str] = {}
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
        for i, page in enumerate(doc, start=1):
            # Postgres text columns reject NUL characters, which some PDFs contain.
            pages[i] = page.get_text("text").replace("\x00", "")
    return pages


def is_probably_scanned(pages: dict[int, str]) -> bool:
    """True if more than 50% of pages have fewer than 50 characters (no text layer)."""
    if not pages:
        return True
    empty = sum(1 for text in pages.values() if len(text.strip()) < SCANNED_PAGE_CHARS)
    return empty > len(pages) / 2


def with_page_markers(pages: dict[int, str]) -> str:
    """Render pages as '[PAGE 1]\\n...\\n\\n[PAGE 2]\\n...'."""
    return "\n\n".join(f"[PAGE {no}]\n{pages[no].strip()}" for no in sorted(pages))
