"""Feature 1: Literature matrix + Feature 4: bilingual EN/BM output. Owner: Person A."""

from __future__ import annotations


def run_extraction(pdf_bytes: bytes, output_language: str) -> dict:
    """Extract pages, save paper + pages to DB, call chat_json with PaperExtraction,
    verify every cell's quote, store matrix cells, log 'matrix_extracted'.
    output_language is 'EN' or 'BM'. Returns the row dict for the table."""
    raise NotImplementedError("owner: A")
