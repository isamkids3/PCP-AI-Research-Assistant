"""Feature 2 agent: LangGraph tool-calling reference-repair agent. Owner: Person C.

Called by B's references.py. Tools: crossref_by_doi, crossref_search,
openalex_search, openalex_by_author_year, web_search (max 3 web searches per
reference). Recursion/step limit 10. The agent proposes; code decides (B
re-checks the score). Save every tool call + result to events ('ref_repair_step')."""

from __future__ import annotations

from core.schemas import ParsedRef, RepairResult


def repair_reference(ref: ParsedRef) -> RepairResult:
    """Run the repair agent for one reference that came back possible_match or
    not_found. Databases first; web_search only after they fail. Stop at a
    confident match or the step limit; never invent metadata."""
    raise NotImplementedError("owner: C")
