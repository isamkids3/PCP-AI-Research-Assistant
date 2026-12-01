"""Text normalisation and quote verification (Section 4.2). Owner: Person A."""

from __future__ import annotations

import re
import unicodedata

from rapidfuzz.fuzz import partial_ratio

# Ligature replacements not handled by NFKC on every platform; apply explicitly.
LIGATURES = {
    "\ufb00": "ff",  # ﬀ
    "\ufb01": "fi",  # ﬁ
    "\ufb02": "fl",  # ﬂ
    "\ufb03": "ffi",  # ﬃ
    "\ufb04": "ffl",  # ﬄ
}

VERIFY_THRESHOLD = 90
MIN_QUOTE_WORDS = 5


def normalise(text: str) -> str:
    """NFKC unicode normalisation, fix ligatures, join words hyphenated across line
    breaks ('meth-\\nod' -> 'method'), collapse whitespace, lowercase."""
    for lig, expanded in LIGATURES.items():
        text = text.replace(lig, expanded)
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)  # hyphenated across line break
    text = re.sub(r"\s+", " ", text)
    return text.strip().lower()


def verify_quote(quote: str, pages: dict[int, str], claimed_page: int) -> tuple[bool, int | None]:
    """Return (verified, actual_page).
    1. Check claimed_page first: partial_ratio(normalise(quote), normalise(page)) >= 90.
    2. If not found there, check all other pages; if found, return (True, that_page)
       — the page is corrected.
    3. Otherwise return (False, None).
    Quotes shorter than 5 words are never verified (too easy to match by chance)."""
    if len(quote.split()) < MIN_QUOTE_WORDS:
        return False, None

    def found_on(page_no: int) -> bool:
        return partial_ratio(normalise(quote), normalise(pages[page_no])) >= VERIFY_THRESHOLD

    if claimed_page in pages and found_on(claimed_page):
        return True, claimed_page
    for page_no in pages:
        if page_no != claimed_page and found_on(page_no):
            return True, page_no  # quote verified, but on a different page
    return False, None
