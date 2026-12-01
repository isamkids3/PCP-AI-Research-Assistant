"""Schemas for snowballing (Feature 5). Owner: Person C."""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class Candidate(BaseModel):
    """One snowball candidate paper."""

    model_config = ConfigDict(extra="forbid")

    openalex_id: str | None = None
    doi: str | None = None
    title: str | None = None
    year: int | None = None
    abstract: str | None = None
    oa_url: str | None = None
    direction: str  # 'references' | 'cited_by'
    seed_title: str | None = None
    depth: int = 0


class Screen(BaseModel):
    """Screening decision against INCLUSION_CRITERIA."""

    model_config = ConfigDict(extra="forbid")

    decision: Literal["include", "exclude", "uncertain"]
    reason: str  # one sentence, output language, must mention which criterion
    criteria_met: list[str] = []
    criteria_failed: list[str] = []
