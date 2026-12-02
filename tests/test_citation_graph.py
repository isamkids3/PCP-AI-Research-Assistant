"""Tests for features/citation_graph.py (Part 1, owner C). No network: OpenAlex and
the database are mocked; fixture data lives in tests/fixtures/c/citation_graph/."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest

import features.citation_graph as cg
from core.db import DBError

FIXTURES = Path(__file__).parent / "fixtures" / "c" / "citation_graph"

LIBRARY = json.loads((FIXTURES / "library.json").read_text(encoding="utf-8"))
WORKS = LIBRARY["works"]
PAPERS = LIBRARY["papers"]


def fake_get_work(identifier: str) -> dict | None:
    if identifier.startswith("10."):
        return WORKS.get(identifier)
    return WORKS.get(identifier.removeprefix("https://openalex.org/"))


def fake_search_works(query: str, per_page: int = 3) -> list[dict]:
    return list(LIBRARY.get("title_search_results") or [])


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """Mock OpenAlex, the DB papers list and cache for every test."""
    monkeypatch.setattr(cg.openalex, "get_work", fake_get_work)
    monkeypatch.setattr(cg.openalex, "search_works", fake_search_works)
    monkeypatch.setattr(cg, "cache_get_json", lambda key: None)
    monkeypatch.setattr(cg, "cache_set_json", lambda key, value: None)
    monkeypatch.setattr(cg, "_library_papers", lambda: PAPERS)
    monkeypatch.setattr("core.events.log_event", lambda *a, **k: None)


def kinds(edges):
    return [e.kind for e in edges]


def test_direct_citation_edge_only_when_id_in_referenced_works():
    # Beta's referenced_works contains W1 (Alpha's OpenAlex id): one cites edge.
    graph = cg.build_citation_graph()
    cites = [e for e in graph.edges if e.kind == "cites"]
    assert len(cites) == 1
    assert cites[0].source == "p-beta" and cites[0].target == "p-alpha"
    assert cites[0].weight == 1
    # Alpha references W10/W11 (not her papers): no other direct edges.
    assert graph.stats["direct_citations"] == 1


def test_shared_reference_edge_at_exactly_min_shared():
    # Alpha and Beta both reference W10 and W11 (2 shared).
    graph = cg.build_citation_graph(min_shared=2)
    shared = [e for e in graph.edges if e.kind == "shared_refs"]
    assert len(shared) == 1
    assert shared[0].weight == 2
    assert {shared[0].source, shared[0].target} == {"p-alpha", "p-beta"}

    # At min_shared=3 the pair no longer qualifies.
    graph3 = cg.build_citation_graph(min_shared=3)
    assert [e for e in graph3.edges if e.kind == "shared_refs"] == []


def test_missing_paper_requires_min_cited_by_and_not_in_library():
    # W10 and W11 are each cited by 2 of her 3 papers (alpha, beta).
    graph = cg.build_citation_graph(min_cited_by=2)
    missing = [n for n in graph.nodes if n.kind == "missing"]
    assert {n.id for n in missing} == {"W10", "W11"}
    for node in missing:
        assert node.cited_by_count_in_library == 2
    # Cites-missing edges connect each citing library paper to the missing node.
    missing_edges = [e for e in graph.edges if e.kind == "cites_missing"]
    assert {e.target for e in missing_edges} == {"W10", "W11"}
    assert len(missing_edges) == 4  # 2 papers x 2 missing works

    # With min_cited_by=3 no missing papers qualify.
    graph3 = cg.build_citation_graph(min_cited_by=3)
    assert [n for n in graph3.nodes if n.kind == "missing"] == []

    # A work already in the library is never a missing paper: make W10 Alpha's
    # own resolution by pointing a paper at it via a DOI.
    library_w10 = [dict(p) for p in PAPERS]
    library_w10[0] = dict(library_w10[0], doi="10.1000/missing10")
    with patch.object(cg, "_library_papers", lambda: library_w10):
        graph_w10 = cg.build_citation_graph(min_cited_by=2)
    missing_ids = {n.id for n in graph_w10.nodes if n.kind == "missing"}
    assert "W10" not in missing_ids


def test_top_15_limit_respected():
    # 20 distinct referenced works, each cited by both alpha and beta.
    many_refs = [f"https://openalex.org/W{i}" for i in range(100, 120)]
    works = {
        "10.1000/alpha": dict(WORKS["10.1000/alpha"], referenced_works=many_refs),
        "10.1000/beta": dict(
            WORKS["10.1000/beta"],
            referenced_works=["https://openalex.org/W1"] + many_refs,
        ),
    }

    def get_many(identifier: str) -> dict | None:
        if identifier.startswith("10."):
            return works.get(identifier)
        wid = identifier.removeprefix("https://openalex.org/")
        return {
            "id": f"https://openalex.org/{wid}",
            "title": f"Work {wid}",
            "publication_year": 2010,
        }

    with patch.object(cg.openalex, "get_work", get_many):
        graph = cg.build_citation_graph(min_cited_by=2, max_missing=15)
    missing = [n for n in graph.nodes if n.kind == "missing"]
    assert len(missing) == 15


def test_unresolvable_paper_becomes_unresolved_node():
    # p-gamma has no DOI and title search returns nothing.
    graph = cg.build_citation_graph()
    unresolved = [n for n in graph.nodes if n.kind == "unresolved"]
    assert len(unresolved) == 1
    assert unresolved[0].id == "p-gamma"
    assert graph.stats["unresolved"] == 1
    # Never dropped: the paper's own title is kept; the marker goes in the label.
    assert unresolved[0].title == "A local thesis not indexed anywhere"
    assert "Not found in OpenAlex" in unresolved[0].label


def test_openalex_error_does_not_raise():
    def boom(*_a, **_k):
        raise RuntimeError("network down")

    with (
        patch.object(cg.openalex, "get_work", boom),
        patch.object(cg.openalex, "search_works", boom),
    ):
        graph = cg.build_citation_graph()
    # Every paper degrades to an unresolved node; no exception escapes.
    assert graph.stats["papers"] == 3
    assert graph.stats["unresolved"] == 3
    assert all(n.kind == "unresolved" for n in graph.nodes)


def test_database_error_returns_empty_graph():
    with patch.object(cg, "_library_papers", side_effect=DBError("db down")):
        graph = cg.build_citation_graph()
    assert graph.nodes == []
    assert graph.stats["papers"] == 0


def test_accept_missing_paper_uses_discover_save_path():
    inserted = {}

    def fake_insert(row: dict) -> str:
        inserted.update(row)
        return "new-paper-id"

    with (
        patch.object(cg.db, "insert_paper", side_effect=fake_insert) as mock_insert,
        patch.object(cg.db, "list_papers", lambda: PAPERS),
    ):
        paper_id = cg.accept_missing_paper("W10")
    assert paper_id == "new-paper-id"
    # Exactly Discover's row shape: source='suggested', status='accepted', reason.
    assert inserted["source"] == "suggested"
    assert inserted["status"] == "accepted"
    assert inserted["suggestion_reason"] == "Cited by 2 of your papers"
    assert inserted["openalex_id"] == "W10"
    assert mock_insert.call_count == 1


def test_accept_missing_paper_skips_existing():
    papers = [dict(PAPERS[0], doi="10.1000/missing10", openalex_id="W10", status="accepted")]

    def should_not_insert(row: dict) -> str:
        raise AssertionError("insert must not be called for an existing paper")

    with (
        patch.object(cg.db, "list_papers", lambda: papers),
        patch.object(cg.db, "insert_paper", should_not_insert),
    ):
        paper_id = cg.accept_missing_paper("W10")
    assert paper_id == "p-alpha"


def test_graph_cached_with_paper_fingerprint():
    cache_writes = []

    def record_set(key: str, value):
        cache_writes.append(key)

    with patch.object(cg, "cache_set_json", record_set):
        cg.build_citation_graph(min_shared=2, min_cited_by=2)
    assert any("citation_graph:graph:" in key for key in cache_writes)
    assert any("citation_graph:resolution:" in key for key in cache_writes)


def test_cache_hit_returns_cached_graph_without_openalex_or_event(monkeypatch):
    fresh = cg.build_citation_graph()
    events = []

    def no_openalex(*_a, **_k):
        raise AssertionError("OpenAlex must not be called on a cache hit")

    monkeypatch.setattr(cg, "cache_get_json", lambda key: fresh.model_dump())
    monkeypatch.setattr(cg.openalex, "get_work", no_openalex)
    monkeypatch.setattr(cg.openalex, "search_works", no_openalex)
    monkeypatch.setattr("core.events.log_event", lambda *a, **k: events.append(a))
    cached = cg.build_citation_graph()
    assert cached == fresh
    assert events == []


def test_fresh_build_logs_graph_built_once(monkeypatch):
    events = []
    monkeypatch.setattr("core.events.log_event", lambda t, d: events.append(t))
    cg.build_citation_graph()
    assert events == ["graph_built"]


def test_graph_cache_key_changes_when_a_paper_changes():
    key = cg._graph_cache_key(PAPERS, min_shared=1)
    edited = [dict(PAPERS[0], title="A new title")] + PAPERS[1:]
    assert cg._graph_cache_key(edited, min_shared=1) != key
    assert cg._graph_cache_key(PAPERS, min_shared=2) != key


def test_superset_build_keeps_single_shared_reference_links():
    graph = cg.build_citation_graph(min_shared=1, min_cited_by=2)
    weights = sorted(e.weight for e in graph.edges if e.kind == "shared_refs")
    assert weights and min(weights) >= 1
    assert len(weights) >= len(
        [e for e in cg.build_citation_graph(min_shared=2).edges if e.kind == "shared_refs"]
    )


def test_accept_stores_bare_doi_and_uses_given_count():
    inserted = {}

    def fake_insert(row: dict) -> str:
        inserted.update(row)
        return "new-id"

    def no_count(_work_id):
        raise AssertionError("count must not be recomputed when cited_by is given")

    with (
        patch.object(cg.db, "insert_paper", side_effect=fake_insert),
        patch.object(cg.db, "list_papers", lambda: []),
        patch.object(cg, "_citing_count_for", no_count),
    ):
        cg.accept_missing_paper("W10", cited_by=3)
    assert inserted["doi"] == "10.1000/missing10"  # bare, like every other papers row
    assert inserted["suggestion_reason"] == "Cited by 3 of your papers"
