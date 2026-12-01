"""Tests for core/pdf.py (Section 4.3). Tiny PDFs are generated in-test with PyMuPDF;
no network, no DB."""

import pymupdf

from core.pdf import extract_pages, is_probably_scanned, with_page_markers


def make_pdf(page_texts: list[str]) -> bytes:
    """Build an in-memory PDF with one page per given text."""
    doc = pymupdf.open()
    for text in page_texts:
        page = doc.new_page()
        page.insert_text((72, 72), text)
    return doc.tobytes()


def test_extract_pages_returns_indexed_text():
    pdf = make_pdf(["Hello page one", "Hello page two"])
    pages = extract_pages(pdf)
    assert 1 in pages and 2 in pages
    assert "Hello page one" in pages[1]
    assert "Hello page two" in pages[2]


def test_with_page_markers():
    pdf = make_pdf(["Alpha text", "Beta text"])
    pages = extract_pages(pdf)
    marked = with_page_markers(pages)
    assert "[PAGE 1]" in marked
    assert "[PAGE 2]" in marked
    assert marked.index("[PAGE 1]") < marked.index("Alpha text") < marked.index("[PAGE 2]")


def test_blank_pages_count_as_scanned():
    pdf = make_pdf(["", "", ""])
    pages = extract_pages(pdf)
    assert is_probably_scanned(pages) is True


def test_majority_blank_is_scanned():
    pdf = make_pdf(["", "", "Some real content here that is long enough to count as text."])
    pages = extract_pages(pdf)
    assert is_probably_scanned(pages) is True  # 2 of 3 pages are blank


def test_text_pages_are_not_scanned():
    pdf = make_pdf(
        [
            "Introduction to the study of bilingual education in Malaysia.",
            "The methodology involved semi-structured interviews with teachers.",
        ]
    )
    pages = extract_pages(pdf)
    assert is_probably_scanned(pages) is False


def test_empty_pages_dict_is_scanned():
    assert is_probably_scanned({}) is True
