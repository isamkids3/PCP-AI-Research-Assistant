"""Feature 2: Reference checker pipeline (parsing, lookups, classification). Owner: Person B."""

from __future__ import annotations


def parse_references(batch: list[str]) -> list:
    """Parse reference strings with chat_json in batches of 10; regex-extract DOIs
    (10\\.\\d{4,9}/\\S+, strip trailing punctuation) and prefer the regex result."""
    raise NotImplementedError("owner: B")


def classify(ref, candidate: dict) -> dict:
    """Score candidate vs ref with rapidfuzz token_set_ratio on normalised titles and
    apply the thresholds: >=90 verified/mismatch (compare year+DOI), 75-89
    possible_match, <75 not_found (never say a reference is fake)."""
    raise NotImplementedError("owner: B")


def check_document(docx_bytes: bytes) -> dict:
    """Full pipeline: read .docx, find the reference list heading
    (References|Reference List|Bibliography|Rujukan|Bibliografi), parse, look up,
    in-text vs list cross-check, format checks, log 'references_checked'."""
    raise NotImplementedError("owner: B")
