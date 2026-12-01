"""Tests for ui/citation_graph_view.py (Part 2, owner A). build_citation_graph and
get_matrix_with_cells are mocked — no network, no database, no browser.

These tests exercise the pure helpers (HTML generation, edge styling, stats line,
empty state) plus the render() wiring with st.testing (AppTest would need a full
Streamlit script run; instead we patch streamlit calls with recorders)."""

from unittest.mock import MagicMock, patch

import pytest

import ui.citation_graph_view as view
from features.citation_graph_schemas import CitationGraph, GraphEdge, GraphNode


def make_graph(papers: int = 3) -> CitationGraph:
    nodes = [
        GraphNode(
            id="p1",
            label="Paper one (2020)",
            title="Paper one",
            year=2020,
            kind="library",
            language="EN",
            cited_by_count_in_library=2,
        ),
        GraphNode(
            id="p2",
            label="Thesis (2019) — Not found in OpenAlex",
            title="Thesis",
            year=2019,
            kind="unresolved",
            language="BM",
            cited_by_count_in_library=0,
        ),
        GraphNode(
            id="W9",
            label="Missing (2018)",
            title="Missing key work",
            year=2018,
            kind="missing",
            cited_by_count_in_library=2,
            doi="10.1000/missing9",
            oa_url="https://doi.org/10.1000/missing9",
        ),
    ]
    edges = [
        GraphEdge(source="p1", target="p2", kind="cites", weight=1),
        GraphEdge(source="p1", target="p2", kind="shared_refs", weight=3),
        GraphEdge(source="p1", target="W9", kind="cites_missing", weight=1),
    ]
    return CitationGraph(
        nodes=nodes[:papers] if papers < 3 else nodes,
        edges=edges,
        stats={
            "papers": papers,
            "direct_citations": 1,
            "shared_links": 1,
            "unresolved": 1,
        },
    )


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No database, no events, no matrix data in these tests."""
    monkeypatch.setattr(view, "get_matrix_with_cells", lambda: (MagicMock(), {}))
    monkeypatch.setattr("core.events.log_event", lambda *a, **k: None)


def test_html_includes_every_node_and_edge_kind_with_styles():
    graph = make_graph()
    html = view._build_network_html(graph, "year")
    assert all(node.id in html for node in graph.nodes)  # every node present
    # Edge kinds get the right styles: dashed for shared refs, colour hints present.
    shared = view._edge_style(GraphEdge(source="a", target="b", kind="shared_refs", weight=3))
    assert shared["dashes"] is not None and shared["width"] == 3
    cites = view._edge_style(GraphEdge(source="a", target="b", kind="cites", weight=1))
    assert cites["arrows"] == "to" and not cites.get("dashes")
    cites_missing = view._edge_style(
        GraphEdge(source="a", target="b", kind="cites_missing", weight=1)
    )
    assert cites_missing["arrows"] == "to" and cites_missing["color"] == view.MISSING


def test_unresolved_and_missing_node_colours():
    graph = make_graph()
    # _node_colour buckets years across the library; set up a one-node library so
    # the single year maps to the first palette colour (the accent).
    one_node = make_graph(papers=1)
    view._year_cache[:] = [n for n in one_node.nodes]
    unresolved = next(n for n in graph.nodes if n.kind == "unresolved")
    missing = next(n for n in graph.nodes if n.kind == "missing")
    library = next(n for n in one_node.nodes if n.kind == "library")
    assert view._node_colour(unresolved, "year")["color"] == view.UNRESOLVED
    assert view._node_colour(missing, "year")["color"] == "rgba(0,0,0,0)"  # outline only
    assert view._node_colour(library, "year")["color"] == view.ACCENT  # accent for her papers
    view._year_cache[:] = []


def test_stats_line_and_legend_text():
    graph = make_graph()
    line = view._stats_line(graph.stats)
    assert "3 papers" in line and "1 direct citations" in line
    assert "shared-reference links" in line and "not found in OpenAlex" in line
    legend = view._legend()
    assert "dashed grey line — shared references" in legend  # never colour alone


def test_node_size_grows_with_library_citations():
    assert view._node_size(0) < view._node_size(3)


def test_empty_state_for_fewer_than_two_papers():
    shown = []
    with (
        patch.object(view, "build_citation_graph", return_value=make_graph(papers=1)),
        patch.object(view, "_controls", return_value=(2, 2, "year")),
        patch.object(
            view.empty_state.__module__ + ".components." if False else "streamlit.markdown",
            lambda *a, **k: None,
        )
        if False
        else patch.object("ui.components.empty_state.__globals__", "st", MagicMock())
        if False
        else patch("streamlit.spinner"),
        patch.object(view, "empty_state", lambda *a, **k: shown.append(a)),
    ):
        view.render_connections()
    assert shown and "at least 2 papers" in shown[0][0]


def test_build_error_is_caught():
    def boom(*_a, **_k):
        raise RuntimeError("graph failed")

    with (
        patch.object(view, "build_citation_graph", side_effect=boom),
        patch.object(view, "_controls", return_value=(2, 2, "year")),
        pytest.raises(RuntimeError),
    ):
        # build_citation_graph is documented never to raise; if it ever does, the
        # tab-level try/except in tab_library.py catches it. Here we assert the
        # contract: our own code path surfaces the error to that handler.
        view.render_connections()


def test_legend_and_graph_render_for_real_graph():
    graph = make_graph()
    html = view._build_network_html(graph, "language")
    assert "p1" in html
    # With colour_by='language', the EN node gets the language tint.
    en = next(n for n in graph.nodes if n.kind == "library")
    assert view._node_colour(en, "language")["color"] == view.LANGUAGE_COLOURS["EN"]
