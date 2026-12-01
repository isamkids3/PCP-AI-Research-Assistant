"""Text normalisation and quote verification. Owner: Person A."""

from __future__ import annotations


def normalise(text: str) -> str:
    """NFKC unicode normalisation, fix ligatures, join words hyphenated across line
    breaks ('meth-\\nod' -> 'method'), collapse whitespace, lowercase."""
    raise NotImplementedError("owner: A")


def verify_quote(quote: str, pages: dict[int, str], claimed_page: int) -> tuple[bool, int | None]:
    """Return (verified, actual_page).
    1. Check claimed_page first: rapidfuzz.fuzz.partial_ratio(normalise(quote),
       normalise(page)) >= 90.
    2. If not found there, check all other pages; if found, return (True, that_page)
       — the page is corrected.
    3. Otherwise return (False, None).
    Quotes shorter than 5 words are never verified (too easy to match by chance)."""
    raise NotImplementedError("owner: A")
