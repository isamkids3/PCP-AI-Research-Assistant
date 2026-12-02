"""Tests for ui/citation_graph_view.py (Part 2, owner A). build_citation_graph and the
matrix are mocked — no network, no database, no browser. The page's JavaScript is
checked in the browser (see the PR's verification notes); here we test the Python side:
the payload, safe embedding and the Streamlit wiring."""

from __future__ import annotations

import json
import re
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

import ui.citation_graph_view as view
from features.citation_graph_schemas import CitationGraph, GraphEdge, GraphNode


def make_graph(papers: int = 3, title: str = "Paper one") -> CitationGraph:
    nodes = [
        GraphNode(
            id="p1",
            label="Paper one (2020)",
            title=title,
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
        nodes=nodes,
        edges=edges,
        stats={"papers": papers, "direct_citations": 1, "shared_links": 1, "unresolved": 1},
    )


MATRIX = pd.DataFrame(
    [{"Paper ID": "p1", "Title": "Paper one"}, {"Paper ID": "p2", "Title": "Thesis"}],
    index=pd.RangeIndex(1, 3, name="No."),
)
CELLS = {"p1": {"aim": {"value": "To explore.", "verified": True, "page": 2}}}


@pytest.fixture(autouse=True)
def fresh_graph_cache():
    """st.cache_data keeps graphs across calls: start every test empty."""
    view._cached_graph.clear()
    yield
    view._cached_graph.clear()


def _payload_from_html(html: str) -> dict:
    match = re.search(r"const DATA = (\{.*?\});\n", html, re.S)
    assert match, "graph data not embedded"
    return json.loads(match.group(1))


def test_payload_has_every_kind_and_matrix_numbers():
    payload = view._graph_payload(make_graph(), {"p1": 1, "p2": 2})
    assert {n["kind"] for n in payload["nodes"]} == {"library", "unresolved", "missing"}
    assert {e["kind"] for e in payload["edges"]} == {"cites", "shared_refs", "cites_missing"}
    numbers = {n["id"]: n["number"] for n in payload["nodes"]}
    assert numbers == {"p1": 1, "p2": 2, "W9": None}
    missing = next(n for n in payload["nodes"] if n["kind"] == "missing")
    assert missing["cited_by"] == 2 and missing["doi"] == "10.1000/missing9"


def test_html_embeds_data_and_uses_no_pyvis_files():
    html = view.build_graph_html(make_graph(), {"p1": 1})
    assert view.DATA_PLACEHOLDER not in html
    assert _payload_from_html(html)["nodes"][0]["number"] == 1
    assert "lib/bindings/utils.js" not in html
    assert "vis-network/9.1.2/" in html  # pinned version


def test_hostile_title_cannot_break_out_of_the_script():
    evil = '</script><script>alert("x")</script><!--'
    html = view.build_graph_html(make_graph(title=evil))
    assert evil not in html
    assert "<script>alert" not in html
    # The template's own script tags are the only ones; the data stays intact as JSON.
    assert html.count("</script>") == 2
    assert any(n["title"] == evil for n in _payload_from_html(html)["nodes"])


def test_render_uses_st_iframe_not_components():
    import inspect

    assert "streamlit.components" not in inspect.getsource(view)
    with (
        patch.object(view, "build_citation_graph", return_value=make_graph()) as build,
        patch.object(view.st, "iframe") as iframe,
        patch.object(view.st, "spinner"),
        patch.object(view.st, "caption"),
        patch.object(view, "_selected_paper_details"),
        patch.object(view, "_missing_table"),
        patch.object(view, "_list_view"),
    ):
        view.render_connections(MATRIX, CELLS)
    build.assert_called_once_with(**view.SUPERSET)
    html = iframe.call_args.args[0]
    assert iframe.call_args.kwargs["height"] == view.GRAPH_HEIGHT_PX
    assert _payload_from_html(html)["nodes"][0]["number"] == 1


def test_empty_state_for_fewer_than_two_papers():
    shown = []
    with (
        patch.object(view, "build_citation_graph", return_value=make_graph(papers=1)),
        patch.object(view.st, "spinner"),
        patch.object(view.st, "iframe") as iframe,
        patch.object(view, "empty_state", lambda *a, **k: shown.append(a)),
    ):
        view.render_connections(MATRIX, CELLS)
    assert shown and "at least 2 papers" in shown[0][0]
    iframe.assert_not_called()


def test_build_error_is_caught_and_shown():
    def boom(**_kwargs):
        raise RuntimeError("graph failed")

    errors = []
    with (
        patch.object(view, "build_citation_graph", side_effect=boom),
        patch.object(view.st, "spinner"),
        patch.object(view.st, "error", lambda msg: errors.append(msg)),
    ):
        view.render_connections(MATRIX, CELLS)  # must not raise
    assert errors and "graph failed" in errors[0]


def test_matrix_numbers_follow_the_table():
    assert view._matrix_numbers(MATRIX) == {"p1": 1, "p2": 2}
    assert view._matrix_numbers(pd.DataFrame()) == {}


def test_render_fetches_matrix_only_when_not_given():
    fetch = MagicMock(return_value=(MATRIX, CELLS))
    with (
        patch.object(view, "get_matrix_with_cells", fetch),
        patch.object(view, "build_citation_graph", return_value=make_graph(papers=1)),
        patch.object(view.st, "spinner"),
        patch.object(view, "empty_state"),
    ):
        view.render_connections(MATRIX, CELLS)
        fetch.assert_not_called()
        view.render_connections()
        fetch.assert_called_once()


def _render_quietly(df=MATRIX):
    with (
        patch.object(view.st, "iframe"),
        patch.object(view.st, "spinner"),
        patch.object(view.st, "caption"),
        patch.object(view, "_selected_paper_details"),
        patch.object(view, "_missing_table"),
        patch.object(view, "_list_view"),
    ):
        view.render_connections(df, CELLS)


def test_reruns_with_the_same_library_reuse_the_cached_graph():
    with patch.object(view, "build_citation_graph", return_value=make_graph()) as build:
        _render_quietly()
        _render_quietly()
    assert build.call_count == 1


def test_a_changed_library_rebuilds():
    bigger = pd.concat(
        [MATRIX, pd.DataFrame([{"Paper ID": "p3", "Title": "New paper"}], index=[3])]
    )
    with patch.object(view, "build_citation_graph", return_value=make_graph()) as build:
        _render_quietly()
        _render_quietly(bigger)
    assert build.call_count == 2


def test_accept_clears_the_graph_cache():
    graph = make_graph()
    with (
        patch.object(view.st, "expander"),
        patch.object(view.st, "markdown"),
        patch.object(view.st, "button", return_value=True),
        patch.object(view.st, "success"),
        patch.object(view.st, "rerun"),
        patch("features.citation_graph.accept_missing_paper") as accept,
        patch.object(view._cached_graph, "clear") as clear,
    ):
        view._missing_table(graph)
    accept.assert_called_once_with("W9", cited_by=2)
    clear.assert_called_once()


def test_library_tab_puts_connections_above_the_upload_section(monkeypatch):
    import ui.tab_library as tab

    order: list[str] = []
    monkeypatch.setattr(tab, "flag", lambda name: True)
    monkeypatch.setattr(tab, "output_language_code", lambda: "EN")
    monkeypatch.setattr(tab, "get_matrix_with_cells", lambda: (MATRIX, CELLS))
    monkeypatch.setattr(tab, "_upload_section", lambda language: order.append("upload"))
    monkeypatch.setattr(tab, "_matrix_table", lambda *a: order.append("matrix"))
    monkeypatch.setattr(tab, "_suggested_section", lambda: order.append("suggested"))
    monkeypatch.setattr(tab, "_summary_section", lambda *a: order.append("summary"))
    monkeypatch.setattr(tab, "render_connections", lambda *a: order.append("connections"))
    slots: list[str] = []

    class Slot:
        def __init__(self):
            self.name = ["summary_slot", "connections_slot"][len(slots)]
            slots.append(self.name)

        def __enter__(self):
            order.append(f"enter:{self.name}")

        def __exit__(self, *_a):
            return False

    monkeypatch.setattr(tab.st, "container", Slot)
    monkeypatch.setattr(tab.st, "title", lambda *a, **k: None)
    monkeypatch.setattr(tab.st, "subheader", lambda text: order.append(f"heading:{text}"))
    tab.render()
    # Slots are created in page order right under the title (summary, then connections)...
    assert slots == ["summary_slot", "connections_slot"]
    # ...and filled after the upload section ran, so new papers are included.
    assert order.index("upload") < order.index("enter:connections_slot")
    assert "heading:Connections between your papers" in order


def test_flag_off_shows_no_connections_section(monkeypatch):
    import ui.tab_library as tab

    headings: list[str] = []
    monkeypatch.setattr(tab, "flag", lambda name: False)
    monkeypatch.setattr(tab.st, "subheader", lambda text: headings.append(text))
    with patch.object(tab, "render_connections") as render:
        tab._connections_section(MATRIX, CELLS)
    render.assert_not_called()
    assert headings == []
