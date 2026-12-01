"""Feature 5: Citation chasing (snowballing) via a LangGraph StateGraph. Owner: Person C.

State: run_id, queue, seen, pending, results, max_depth, max_candidates, log.
Nodes: pick_seed -> fetch_neighbours -> screen -> decide_follow -> conditional back
to pick_seed or END. Recursion limit 100; real limits enforced in code.
Stream updates to the UI; render the graph's Mermaid diagram in the Discover tab."""

from __future__ import annotations


def run_snowball(seeds: list[dict], max_depth: int = 1, max_candidates: int = 30) -> dict:
    """Build and invoke the snowball graph. seeds: [{title, doi or openalex_id}].
    Returns {'run_id': ..., 'results': [...], 'log': [...]}."""
    raise NotImplementedError("owner: C")
