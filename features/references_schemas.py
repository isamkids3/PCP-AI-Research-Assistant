"""Schemas for the reference checker (Feature 2). Owner: Person B."""

from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict

from core.schemas import ParsedRef


class ParsedRefList(BaseModel):
    """chat_json wrapper: a batch of parsed reference entries."""

    model_config = ConfigDict(extra="forbid")

    items: list[ParsedRef] = []


@dataclass
class CitationKey:
    """One in-text citation occurrence, e.g. (Smith, 2020a).

    `surname` is the normalised first-author surname and `year` includes any
    suffix ("2020a", "n.d."). `text` is the original citation as it appeared.
    """

    surname: str
    year: str
    text: str

    def as_tuple(self) -> tuple[str, str]:
        return (self.surname, self.year)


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
