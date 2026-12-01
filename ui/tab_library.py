"""Library & Matrix tab (Features 1 + 4, Sections 5 + 8). Owner: Person A."""

import streamlit as st

from core.settings import output_language_code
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


def _matrix_table(language: str) -> None:
    df, cells_by_paper = get_matrix_with_cells()
    if df.empty:
        st.info("No papers extracted yet. Upload PDFs above.")
        return

    years = [y for y in df["Year"].dropna().unique() if y is not None]
    year_filter = st.selectbox("Filter by year", options=["All years"] + sorted(years))
    if year_filter != "All years":
        df = df[df["Year"] == year_filter]

    st.dataframe(df.drop(columns=["Paper ID"]), use_container_width=True)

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
    for paper_id, title in zip(df["Paper ID"], df["Title"]):
        quotes = cells_by_paper.get(paper_id, {})
        with st.expander(f"Quotes — {title}"):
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
    # Feature 4: one global output language, set in the sidebar / Settings tab.
    language = output_language_code()
    _upload_section(language)
    _matrix_table(language)
    _suggested_section()
