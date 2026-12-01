"""Schemas for Ask my library (Feature 6). Owner: Person D."""

from pydantic import BaseModel, ConfigDict


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
    source_id: str  # [S1] style
    quote: str  # verbatim from that source


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: str  # output language, cites like [S1]
    claims: list[Claim]
    insufficient: bool  # true if the sources don't answer the question
