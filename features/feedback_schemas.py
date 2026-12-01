"""Schemas for the feedback tracker (Feature 3). Owner: Person D."""

from pydantic import BaseModel, ConfigDict


class FeedbackItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chapter: str  # one of the chapter names, or "General"
    comment: str  # VERBATIM excerpt of the supervisor's words
    action: str  # short to-do in the output language


class FeedbackList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[FeedbackItem]
