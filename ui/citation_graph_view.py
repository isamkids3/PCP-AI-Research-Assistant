"""Connections view: how her papers relate, Obsidian-style (Part 2). Owner: Person A.

Renders the citation graph built by features/citation_graph.py (owner C) as our own
small vis-network page (ui/assets/connections_graph.html), embedded with st.iframe.
The page does all styling, filtering and highlighting in the browser, so its
controls respond instantly without a Streamlit rerun. Python builds the graph once
(a superset of every threshold the controls offer; cached by the data layer).

Things that need Python or the database stay below the graph in Streamlit: the
stats line, the matrix row for a chosen paper, "Add to library as suggestion" for
missing papers, and a plain-text list of connections (an accessible alternative to
the canvas). The Library tab calls render_connections() only when
flag("citation_graph") is on and the section is open."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import streamlit as st

from features.citation_graph import build_citation_graph
from features.citation_graph_schemas import CitationGraph
from features.matrix import get_matrix_with_cells
from ui.components import empty_state, status_text

GRAPH_HEIGHT_PX = 560
TEMPLATE_PATH = Path(__file__).parent / "assets" / "connections_graph.html"
DATA_PLACEHOLDER = "__GRAPH_DATA__"

# Build once with the loosest thresholds; the in-graph controls narrow it down.
SUPERSET = {"min_shared": 1, "min_cited_by": 2, "max_missing": 15}

# Characters that could end the <script> block or break JS string parsing.
_JSON_ESCAPES = {"<": "\\u003c", ">": "\\u003e", "&": "\\u0026", " ": "\\u2028", " ": "\\u2029"}


def _library_signature(df: pd.DataFrame) -> tuple:
    """The library's identity for the cache: a new or edited paper changes it."""
    if df is None or df.empty or "Paper ID" not in df:
        return ()
    years = df["Year"] if "Year" in df else [None] * len(df)
    titles = df["Title"] if "Title" in df else [""] * len(df)
    return tuple(
        sorted(
            (str(pid), str(title or ""), None if pd.isna(year) else int(year))
            for pid, title, year in zip(df["Paper ID"], titles, years)
        )
    )


@st.cache_data(ttl=3600, show_spinner=False)
def _cached_graph(signature: tuple) -> dict:
    """Build (or fetch from the DB cache) the graph once per library. Reruns with the
    same library reuse it: no database or OpenAlex work, and identical page HTML, so
    Streamlit keeps the existing iframe (layout, zoom and panel settings survive)."""
    return build_citation_graph(**SUPERSET).model_dump()


def _graph_payload(graph: CitationGraph, numbers: dict[str, int]) -> dict:
    """Plain data for the page: nodes (with matrix numbers) and edges."""
    return {
        "nodes": [
            {
                "id": node.id,
                "label": node.label,
                "title": node.title,
                "year": node.year,
                "kind": node.kind,
                "language": node.language,
                "cited_by": node.cited_by_count_in_library,
                "doi": node.doi,
                "oa_url": node.oa_url,
                "number": numbers.get(node.id),
            }
            for node in graph.nodes
        ],
        "edges": [
            {"source": e.source, "target": e.target, "kind": e.kind, "weight": e.weight}
            for e in graph.edges
        ],
    }


def _safe_json(payload: dict) -> str:
    """JSON that is safe to place inside an inline <script>: titles come from PDFs,
    the LLM and OpenAlex, so '</script>' or '<!--' in one must not end the block."""
    text = json.dumps(payload, ensure_ascii=False)
    for char, escaped in _JSON_ESCAPES.items():
        text = text.replace(char, escaped)
    return text


def build_graph_html(graph: CitationGraph, numbers: dict[str, int] | None = None) -> str:
    """The self-contained graph page with the data filled in."""
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    if template.count(DATA_PLACEHOLDER) != 1:  # e.g. the placeholder copied into a comment
        raise ValueError(f"{TEMPLATE_PATH.name} must contain {DATA_PLACEHOLDER} exactly once")
    return template.replace(DATA_PLACEHOLDER, _safe_json(_graph_payload(graph, numbers or {})))


def _stats_line(stats: dict[str, int]) -> str:
    return (
        f"{stats.get('papers', 0)} papers · {stats.get('direct_citations', 0)} direct citations · "
        f"{stats.get('shared_links', 0)} pairs share references · "
        f"{stats.get('unresolved', 0)} not found in OpenAlex"
    )


def _matrix_numbers(df: pd.DataFrame) -> dict[str, int]:
    """{paper_id: matrix No.} so the graph shows the same numbers as the table."""
    if df is None or df.empty or "Paper ID" not in df:
        return {}
    return {str(pid): int(no) for no, pid in zip(df.index, df["Paper ID"])}


def _selected_paper_details(graph: CitationGraph, df: pd.DataFrame, cells_by_paper: dict) -> None:
    """Selectbox under the graph (the graph can't send clicks back to Python) showing the
    selected paper's matrix row with ✅/⚠️ verification marks."""
    if df is None or df.empty:
        return
    in_matrix = set(df["Paper ID"])
    her_papers = [
        n for n in graph.nodes if n.kind in ("library", "unresolved") and n.id in in_matrix
    ]
    if not her_papers:
        return
    labels = {node.id: node.label for node in her_papers}
    chosen = st.selectbox("Show the matrix row for…", options=list(labels), format_func=labels.get)
    for field, cell in cells_by_paper.get(chosen, {}).items():
        mark = status_text(bool(cell.get("verified")))
        page = f"p. {cell['page']}" if cell.get("page") else ""
        st.markdown(f"**{field.capitalize()}** {mark} {page} — {cell.get('value', '')}")


def _missing_table(graph: CitationGraph) -> None:
    """Papers cited by several of hers that she doesn't have, with an Accept button."""
    from features.citation_graph import accept_missing_paper

    missing = [n for n in graph.nodes if n.kind == "missing"]
    if not missing:
        return
    # A plain expander opens and closes in the browser only (no rerun).
    with st.expander(f"Papers cited by several of yours that you don't have ({len(missing)})"):
        for node in sorted(missing, key=lambda n: -n.cited_by_count_in_library):
            doi_link = f"[{node.doi}](https://doi.org/{node.doi})" if node.doi else "—"
            oa_link = f"[Read online]({node.oa_url})" if node.oa_url else ""
            st.markdown(
                f"**{node.title}** ({node.year or 'n.d.'}) — cited by "
                f"{node.cited_by_count_in_library} of your papers · {doi_link} {oa_link}"
            )
            if st.button("Add to library as suggestion", key=f"graph_accept_{node.id}"):
                try:
                    accept_missing_paper(node.id, cited_by=node.cited_by_count_in_library)
                    # The accepted paper changes the graph but not the matrix signature.
                    _cached_graph.clear()
                    st.success("Added to your library as a suggestion.")
                    st.rerun()
                except Exception as exc:  # noqa: BLE001 — never crash the tab
                    st.error(f"Could not add the paper: {exc}")


def _list_view(graph: CitationGraph) -> None:
    """The graph as text: each of her papers and what it connects to."""
    with st.expander("Connections as a list"):
        _list_view_body(graph)


def _list_view_body(graph: CitationGraph) -> None:
    names = {node.id: node.label for node in graph.nodes}
    links: dict[str, list[str]] = {}
    for edge in graph.edges:
        if edge.kind == "cites":
            text = f"cites {names.get(edge.target, edge.target)}"
        elif edge.kind == "cites_missing":
            text = f"cites {names.get(edge.target, edge.target)} (you don't have it)"
        else:
            plural = "s" if edge.weight != 1 else ""
            text = (
                f"shares {edge.weight} reference{plural} with {names.get(edge.target, edge.target)}"
            )
        links.setdefault(edge.source, []).append(text)
    for node in graph.nodes:
        if node.kind == "missing":
            continue
        items = links.get(node.id) or ["no connections found"]
        st.markdown(f"**{node.label}**\n" + "\n".join(f"- {item}" for item in items))


def render_connections(df: pd.DataFrame | None = None, cells_by_paper: dict | None = None) -> None:
    """The whole Connections section. Pass the matrix the Library tab already loaded
    to avoid fetching it again."""
    if df is None or cells_by_paper is None:
        df, cells_by_paper = get_matrix_with_cells()

    try:
        with st.spinner("Building your citation graph…"):  # only visible on a real build
            graph = CitationGraph.model_validate(_cached_graph(_library_signature(df)))
    except Exception as exc:  # noqa: BLE001 — the graph must never break the tab
        st.error(f"The connections graph isn't available right now: {exc}")
        return

    if graph.stats.get("papers", 0) < 2:
        empty_state(
            "Upload at least 2 papers to see how they connect.",
            "The graph shows direct citations and shared references between your papers.",
        )
        return

    st.caption(_stats_line(graph.stats))
    st.iframe(build_graph_html(graph, _matrix_numbers(df)), height=GRAPH_HEIGHT_PX)
    st.caption(
        "Hover or tap a paper to light up its connections and see details. Drag to move, "
        "scroll or pinch to zoom. Settings are in the graph's top-right corner."
    )
    _selected_paper_details(graph, df, cells_by_paper)
    _missing_table(graph)
    _list_view(graph)
