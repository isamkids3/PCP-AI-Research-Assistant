"""Schemas for the reference checker (Feature 2). Owner: Person B."""

from pydantic import BaseModel, ConfigDict


class RefCheckItem(BaseModel):
    """One item in the reference-check report."""

    model_config = ConfigDict(extra="forbid")

    kind: str  # 'reference' | 'intext_missing_from_list' | 'list_not_cited' | 'format'
    raw: str
    # 'verified' | 'mismatch' | 'possible_match' | 'found_online' | 'not_found' | 'issue'
    status: str
    issue: str | None = None
    matched: dict | None = None
    score: float | None = None
