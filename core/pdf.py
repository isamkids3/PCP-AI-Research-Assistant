"""PDF text extraction via PyMuPDF. Owner: Person A."""


def extract_pages(pdf_bytes: bytes) -> dict[int, str]:
    """Extract text per page with 1-indexed page numbers (page.get_text("text"))."""
    raise NotImplementedError("owner: A")


def is_probably_scanned(pages: dict[int, str]) -> bool:
    """True if > 50% of pages have < 50 characters (no text layer). No OCR attempted."""
    raise NotImplementedError("owner: A")


def with_page_markers(pages: dict[int, str]) -> str:
    """Render pages as '[PAGE 1]\\n...\\n[PAGE 2]\\n...'."""
    raise NotImplementedError("owner: A")
