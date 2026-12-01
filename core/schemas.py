"""Shared Pydantic models used by two or more people (FROZEN — created in Step 0).

Every other model lives in its owner's features/*_schemas.py.
"""

from pydantic import BaseModel, ConfigDict


class ParsedRef(BaseModel):
    """A single reference parsed from her thesis reference list.

    Used by Person B (references.py) and Person C (ref_repair_agent.py)."""

    model_config = ConfigDict(extra="forbid")

    raw: str
    first_author_surname: str | None = None
    authors: list[str] = []
    year: str | None = None  # keep suffixes like "2020a"
    title: str | None = None
    venue: str | None = None
    doi: str | None = None


class RepairResult(BaseModel):
    """Final output of the reference-repair agent.

    Produced by Person C's ref_repair_agent.repair_reference(); the code side
    (Person B) re-checks the score and may override the status."""

    model_config = ConfigDict(extra="forbid")

    status: str  # 'verified' | 'mismatch' | 'possible_match' | 'found_online' | 'not_found'
    matched: dict | None = None  # {title, year, doi, url, source}
    evidence: str = ""


class WebResult(BaseModel):
    """One web search result from Tavily.

    Produced by Person C's web_search.tavily_search()."""

    model_config = ConfigDict(extra="forbid")

    title: str
    url: str
    content: str
