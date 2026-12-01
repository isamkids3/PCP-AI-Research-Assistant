"""Connections view: how her papers relate, Obsidian-style (Part 2). Owner: Person A.

Renders the citation graph built by features/citation_graph.py (owner C) with pyvis,
embedded via streamlit.components.v1.html. Off by default: the Library tab calls
render_connections() only when flag("citation_graph") is true, so the deployed app
is unchanged until the settings row is set.

Styling matches the app's reading-room palette (ui/style.py): her papers in the
accent teal, missing key papers grey with an outline, unresolved papers light grey
with a dashed border. A text legend always accompanies the colours (never colour
alone)."""

from __future__ import annotations

from html import escape

import streamlit as st
import streamlit.components.v1 as components

from features.citation_graph import build_citation_graph
from features.citation_graph_schemas import CitationGraph, GraphEdge, GraphNode
from features.matrix import get_matrix_with_cells
from ui.components import empty_state, status_text

GRAPH_HEIGHT_PX = 600

# Reading-room palette (matches ui/style.py / .streamlit/config.toml).
ACCENT = "#0F5E5B"  # her papers (--rr-teal)
MISSING = "#55514A"  # grey outline, not filled (--rr-grey)
UNRESOLVED = "#ECE8E0"  # light grey, dashed border (--rr-grey-bg)

YEAR_COLOURS = ["#0F5E5B", "#1E6B3E", "#7A4F00", "#9A3832", "#5C574E"]
LANGUAGE_COLOURS = {"EN": "#0F5E5B", "BM": "#7A4F00"}

MIN_NODE_SIZE = 10
NODE_SIZE_STEP = 6

MIN_SHARED_RANGE = (1, 5)
MIN_CITED_BY_RANGE = (2, 5)


def _node_size(cited_by_count_in_library: int) -> int:
    """Bigger node when more of her papers cite it."""
    return MIN_NODE_SIZE + NODE_SIZE_STEP * max(0, cited_by_count_in_library)


def _node_colour(node: GraphNode, colour_by: str) -> dict:
    """pyvis node colour spec: filled accent for her papers, outline grey for
    missing, light dashed for unresolved; year/language tint for her papers."""
    if node.kind == "unresolved":
        return {"color": UNRESOLVED, "border": MISSING, "highlight": UNRESOLVED}
    if node.kind == "missing":
        return {"color": "rgba(0,0,0,0)", "border": MISSING, "highlight": "#ECE8E0"}
    if colour_by == "language" and (node.language or "").upper() in LANGUAGE_COLOURS:
        tint = LANGUAGE_COLOURS[(node.language or "").upper()]
    else:  # colour by year, or language with no match
        years = [n.year or 0 for n in _library_years_cache()]
        tint = YEAR_COLOURS[_year_bucket(node.year, years) % len(YEAR_COLOURS)]
    return {"color": tint, "border": tint, "highlight": tint}


_year_cache: list[GraphNode] = []


def _library_years_cache() -> list[GraphNode]:
    """The library nodes seen in the current render, for year bucketing."""
    return _year_cache


def _year_bucket(year: int | None, years: list[int]) -> int:
    """Position of this year among the library's sorted distinct years."""
    if not years or year is None:
        return 0
    distinct = sorted(set(y for y in years if y))
    return min(distinct.index(year), len(YEAR_COLOURS) - 1) if year in distinct else 0


def _build_network_html(graph: CitationGraph, colour_by: str) -> str:
    """Render the CitationGraph to a self-contained pyvis HTML string."""
    from pyvis.network import Network

    global _year_cache
    _year_cache = [n for n in graph.nodes if n.kind in ("library", "unresolved")]

    net = Network(height=f"{GRAPH_HEIGHT_PX}px", width="100%", directed=True, bgcolor="#FFFFFF")
    net.force_atlas_2based(gravity=-4000)
    for node in graph.nodes:
        title = f"{escape(node.title)}"
        if node.year:
            title += f" ({node.year})"
        if node.kind == "missing":
            title += f" — cited by {node.cited_by_count_in_library} of your papers"
        net.add_node(
            node.id,
            label=node.label,
            title=title,
            size=_node_size(node.cited_by_count_in_library),
            color=_node_colour(node, colour_by),
            borderwidth=2 if node.kind == "unresolved" else 1,
            shape="dot" if node.kind == "library" else "ellipse",
        )
    for edge in graph.edges:
        net.add_edge(
            edge.source,
            edge.target,
            **_edge_style(edge),
        )
    return net.generate_html(notebook=False)


def _edge_style(edge: GraphEdge) -> dict:
    """Direct citations: thin solid arrows. Shared refs: dashed lines, thickness =
    shared count. Citations of a missing paper: light grey arrows."""
    if edge.kind == "cites":
        return {"color": ACCENT, "width": 1, "arrows": "to"}
    if edge.kind == "cites_missing":
        return {"color": MISSING, "width": 1, "arrows": "to"}
    # shared_refs: undirected
    return {"color": "#5C574E", "width": min(edge.weight, 6), "dashes": [6, 4], "arrows": ""}


def _stats_line(stats: dict[str, int]) -> str:
    return (
        f"{stats.get('papers', 0)} papers · {stats.get('direct_citations', 0)} direct citations · "
        f"{stats.get('shared_links', 0)} shared-reference links · "
        f"{stats.get('unresolved', 0)} not found in OpenAlex"
    )


def _legend() -> str:
    return (
        f"**Legend:** ● <span style='color:{ACCENT}'>teal dot</span> — your papers "
        "(bigger = cited by more of your papers) · ○ grey outline — papers you're missing · "
        "dashed grey line — shared references · solid arrow — direct citation"
    )


def _controls() -> tuple[int, int]:
    col1, col2, col3 = st.columns(3)
    with col1:
        min_shared = st.slider(
            "Shared references needed for a link",
            MIN_SHARED_RANGE[0],
            MIN_SHARED_RANGE[1],
            2,
        )
    with col2:
        min_cited_by = st.slider(
            "Of your papers needed to count as missing",
            MIN_CITED_BY_RANGE[0],
            MIN_CITED_BY_RANGE[1],
            2,
        )
    with col3:
        colour_by = st.radio("Colour her papers by", ["year", "language"], horizontal=True)
    return min_shared, min_cited_by, colour_by


def _selected_paper_details(graph: CitationGraph) -> None:
    """Selectbox under the graph (pyvis can't send clicks back to Python) showing the
    selected paper's matrix row with ✅/⚠️ verification marks."""
    her_papers = [n for n in graph.nodes if n.kind in ("library", "unresolved")]
    if not her_papers:
        return
    df, cells_by_paper = get_matrix_with_cells()
    if df.empty:
        return
    labels = {node.id: node.label for node in her_papers}
    options = [node.id for node in her_papers if node.id in set(df["Paper ID"])]
    if not options:
        return
    chosen = st.selectbox("Show the matrix row for…", options=options, format_func=labels.get)
    cells = cells_by_paper.get(chosen, {})
    for field, cell in cells.items():
        mark = status_text(bool(cell.get("verified")))
        page = f"p. {cell['page']}" if cell.get("page") else ""
        st.markdown(f"**{field.capitalize()}** {mark} {page} — {cell.get('value', '')}")


def _missing_table(graph: CitationGraph) -> None:
    """Papers cited by several of hers that she doesn't have, with an Accept button."""
    from features.citation_graph import accept_missing_paper

    missing = [n for n in graph.nodes if n.kind == "missing"]
    if not missing:
        return
    st.subheader("Papers cited by several of yours that you don't have")
    for node in sorted(missing, key=lambda n: -n.cited_by_count_in_library):
        doi_link = f"[{node.doi}](https://doi.org/{node.doi})" if node.doi else "—"
        oa_link = f"[Read online]({node.oa_url})" if node.oa_url else ""
        st.markdown(
            f"**{escape(node.title)}** ({node.year or 'n.d.'}) — cited by "
            f"{node.cited_by_count_in_library} of your papers · {doi_link} {oa_link}"
        )
        if st.button("Add to library as suggestion", key=f"graph_accept_{node.id}"):
            try:
                accept_missing_paper(node.id)
                st.success("Added to your library as a suggestion.")
                st.rerun()
            except Exception as exc:  # noqa: BLE001 — never crash the tab
                st.error(f"Could not add the paper: {exc}")


def render_connections() -> None:
    """The whole Connections section (called from the Library tab when
    flag('citation_graph') is on)."""
    min_shared, min_cited_by, colour_by = _controls()

    with st.spinner("Building your citation graph…"):
        graph = build_citation_graph(min_shared=min_shared, min_cited_by=min_cited_by)

    if graph.stats.get("papers", 0) < 2:
        empty_state(
            "Upload at least 2 papers to see how they connect.",
            "The graph shows direct citations and shared references between your papers.",
        )
        return

    st.caption(_stats_line(graph.stats))
    try:
        html = _build_network_html(graph, colour_by)
    except Exception:  # noqa: BLE001 — the graph must not break the tab
        st.info("The interactive graph could not be drawn — showing the data below.")
        html = None
    if html:
        components.html(html, height=GRAPH_HEIGHT_PX + 20, scrolling=True)
    st.markdown(_legend(), unsafe_allow_html=True)

    _selected_paper_details(graph)
    _missing_table(graph)
