"""Pydantic models for the citation graph (Connections view). Owner: Person C.

Shared between features/citation_graph.py (Part 1, data) and
ui/citation_graph_view.py (Part 2, rendering)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

TITLE_MATCH_THRESHOLD = 90  # token_set_ratio for title resolution


class GraphNode(BaseModel):
    """One node: a library paper, a missing key paper, or an unresolved paper."""

    model_config = ConfigDict(extra="forbid")

    id: str  # paper_id for her papers, OpenAlex ID for missing works
    label: str  # short title + year, for display
    title: str
    year: int | None = None
    kind: Literal["library", "missing", "unresolved"]
    language: str | None = None
    cited_by_count_in_library: int = 0  # how many of her papers cite it
    doi: str | None = None
    oa_url: str | None = None


class GraphEdge(BaseModel):
    """One edge: direct citation, shared-reference link, or citation of a missing
    paper by a library paper."""

    model_config = ConfigDict(extra="forbid")

    source: str
    target: str
    kind: Literal["cites", "shared_refs", "cites_missing"]
    weight: int  # 1 for cites; number of shared references for shared_refs


class CitationGraph(BaseModel):
    """The full graph plus a small stats summary for the header line."""

    model_config = ConfigDict(extra="forbid")

    nodes: list[GraphNode]
    edges: list[GraphEdge]
    stats: dict[str, int]  # papers, direct_citations, shared_links, unresolved
