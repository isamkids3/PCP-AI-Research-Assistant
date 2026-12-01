"""Schemas for the literature matrix (Feature 1). Owner: Person A."""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class Cell(BaseModel):
    """One matrix cell. quote is VERBATIM from the paper in its original language."""

    model_config = ConfigDict(extra="forbid")

    value: str  # short summary, max ~40 words, in OUTPUT language; "Not reported" if absent
    page: int | None = None
    quote: str | None = None  # VERBATIM, 8-40 words, never translated


class PaperExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    authors: str
    year: int | None = None
    doi: str | None = None
    paper_language: Literal["EN", "BM", "OTHER"]
    aim: Cell
    method: Cell
    sample: Cell
    findings: Cell
    limitations: Cell
