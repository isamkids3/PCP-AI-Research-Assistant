"""Library & Matrix tab (Features 1 + 4, Sections 5 + 8). Owner: Person A."""

import streamlit as st

from core.settings import LANGUAGE_LABEL, flag, output_language_code
from features.library_summary import (
    LibrarySummary,
    PaperEntry,
    entries_from_matrix,
    summarise_library,
)
from features.matrix import (
    FIELDS,
    DuplicatePaperError,
    ScannedPdfError,
    export_excel,
    get_matrix_with_cells,
    get_suggested,
    process_paper,
    rerun_paper,
)
from ui.citation_graph_view import render_connections
from ui.components import info_note

SUMMARY_NOTE = "AI-written from your matrix — check the papers before citing."


class _NoSummary(Exception):
    """The summary could not be written (empty library or LLM failure)."""


def _upload_section(language: str) -> None:
    files = st.file_uploader("Upload one or more PDFs", type=["pdf"], accept_multiple_files=True)
    if not files:
        return
    if st.button("Extract matrix"):
        progress = st.progress(0.0)
        for i, file in enumerate(files):
            status = st.empty()
            status.write(f"Processing {file.name}…")
            try:
                with st.spinner(f"Extracting {file.name}"):
                    process_paper(file.getvalue(), file.name, language)
            except DuplicatePaperError:
                st.info(
                    f"{file.name} is already in your library — use “Re-run” below to "
                    "extract it again."
                )
            except ScannedPdfError as exc:
                st.warning(str(exc))
            except Exception as exc:  # noqa: BLE001 — never crash the whole tab
                st.error(f"Could not process {file.name}: {exc}")
            finally:
                status.empty()
                progress.progress((i + 1) / len(files))


@st.cache_data(ttl=3600, show_spinner=False)
def _cached_summary(entries: tuple[PaperEntry, ...], language: str) -> dict | None:
    """Per-process cache on top of chat_json's DB cache: an unchanged library and
    language don't even cost a database read on rerun. Failures (None) are not kept."""
    summary = summarise_library(entries, language)
    if summary is None:
        raise _NoSummary  # st.cache_data never stores exceptions, so a failure retries
    return summary.model_dump()


def _summary_section(df, cells_by_paper: dict[str, dict[str, dict]], language: str) -> None:
    """AI overview of the whole library, citing papers by their matrix number."""
    if df.empty:
        return
    st.subheader("Library summary")
    info_note(SUMMARY_NOTE)
    entries = entries_from_matrix(df, cells_by_paper)
    try:
        with st.spinner("Summarising your library…"):
            summary = LibrarySummary(**_cached_summary(entries, LANGUAGE_LABEL[language]))
    except Exception:  # noqa: BLE001 — the matrix must still render
        st.caption("The library summary isn't available right now.")
        return
    st.markdown(summary.overview)
    for theme in summary.themes:
        papers = f" *(papers {', '.join(str(n) for n in theme.papers)})*" if theme.papers else ""
        st.markdown(f"**{theme.heading}** — {theme.text}{papers}")
    if summary.gaps:
        st.markdown("**Gaps and recurring limitations**")
        st.markdown("\n".join(f"- {gap}" for gap in summary.gaps))


def _matrix_table(df, cells_by_paper: dict[str, dict[str, dict]], language: str) -> None:
    if df.empty:
        st.info("No papers extracted yet. Upload PDFs above.")
        return

    years = [y for y in df["Year"].dropna().unique() if y is not None]
    year_filter = st.selectbox("Filter by year", options=["All years"] + sorted(years))
    if year_filter != "All years":
        df = df[df["Year"] == year_filter]

    st.dataframe(df.drop(columns=["Paper ID"]), width="stretch")

    st.download_button(
        "Download Excel",
        data=export_excel(df),
        file_name="literature_matrix.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )

    _quotes_expanders(df, cells_by_paper, language)


def _quotes_expanders(df, cells_by_paper: dict[str, dict[str, dict]], language: str) -> None:
    """Quote expanders built from the cells get_matrix already loaded (no query per paper)."""
    st.subheader("Quotes")
    other_language = "BM" if language == "EN" else "EN"
    for number, paper_id, title in zip(df.index, df["Paper ID"], df["Title"]):
        quotes = cells_by_paper.get(paper_id, {})
        with st.expander(f"Quotes — [{number}] {title}"):
            for field in FIELDS:
                cell = quotes.get(field)
                if not cell or not cell.get("quote"):
                    continue
                mark = "✅" if cell.get("verified") else "⚠️"
                page = f"p. {cell['page']}" if cell.get("page") else "page unknown"
                st.markdown(f"**{field.capitalize()}** {mark} ({page})")
                st.markdown(f"> {cell['quote']}")
            if st.button(f"Re-run in other language ({other_language})", key=f"rerun_{paper_id}"):
                try:
                    with st.spinner("Re-running extraction…"):
                        rerun_paper(paper_id, other_language)
                    st.success(f"Matrix re-extracted in {other_language}. Quotes stay verbatim.")
                    st.rerun()
                except Exception as exc:  # noqa: BLE001 — never crash the whole tab
                    st.error(f"Re-run failed: {exc}")


def _suggested_section() -> None:
    suggested = get_suggested()
    if not suggested:
        return
    st.subheader("Suggested — no PDF yet")
    for paper in suggested:
        reason = paper.get("suggestion_reason") or ""
        st.markdown(f"- **{paper.get('title') or 'Untitled'}** ({paper.get('year')}) — {reason}")


def render() -> None:
    st.title("Library & Matrix")
    # Filled last (below), but shown here under the title: that way papers extracted in
    # this same run are included and extraction warnings stay visible (no forced rerun).
    # Page order: summary, connections graph, then upload / matrix / quotes / suggested.
    summary_slot = st.container()
    connections_slot = st.container()
    # Feature 4: one global output language, set in the sidebar / Settings tab.
    language = output_language_code()
    _upload_section(language)
    df, cells_by_paper = get_matrix_with_cells()
    _matrix_table(df, cells_by_paper, language)
    _suggested_section()
    with summary_slot:
        _summary_section(df, cells_by_paper, language)
    with connections_slot:
        _connections_section(df, cells_by_paper)


def _connections_section(df, cells_by_paper: dict[str, dict[str, dict]]) -> None:
    """The citation graph as a page section, shown only when flag_citation_graph is on.
    The graph itself is cached in render_connections, so reruns don't rebuild it."""
    if not flag("citation_graph"):
        return
    st.subheader("Connections between your papers")
    try:
        render_connections(df, cells_by_paper)
    except Exception as exc:  # noqa: BLE001 — one section must not break the tab
        st.error(f"Connections view unavailable: {exc}")
