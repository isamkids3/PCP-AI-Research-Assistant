"""Library & Matrix tab (Features 1 + 4, Section 5). Owner: Person A."""

import streamlit as st

from features.matrix import (
    ScannedPdfError,
    export_excel,
    get_matrix,
    get_quotes,
    get_suggested,
    process_paper,
)

FIELDS = ["aim", "method", "sample", "findings", "limitations"]


def _upload_section() -> None:
    files = st.file_uploader("Upload one or more PDFs", type=["pdf"], accept_multiple_files=True)
    language = st.session_state.get("sidebar_language", "EN")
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
            except ScannedPdfError as exc:
                st.warning(str(exc))
            except Exception as exc:  # noqa: BLE001 — never crash the whole tab
                st.error(f"Could not process {file.name}: {exc}")
            finally:
                status.empty()
                progress.progress((i + 1) / len(files))


def _matrix_table() -> None:
    df = get_matrix()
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

    _quotes_expanders(df)


def _quotes_expanders(df) -> None:
    st.subheader("Quotes")
    for paper_id in df["Paper ID"]:
        quotes = get_quotes(paper_id)
        title = df.loc[df["Paper ID"] == paper_id, "Title"].iloc[0]
        with st.expander(f"Quotes — {title}"):
            for field in FIELDS:
                cell = quotes.get(field)
                if not cell or not cell.get("quote"):
                    continue
                mark = "✅" if cell.get("verified") else "⚠️"
                page = f"p. {cell['page']}" if cell.get("page") else "page unknown"
                st.markdown(f"**{field.capitalize()}** {mark} ({page})")
                st.markdown(f"> {cell['quote']}")
            if st.button("Re-run this paper", key=f"rerun_{paper_id}"):
                st.info("Re-run needs the original PDF file — upload it again above.")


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
    _upload_section()
    _matrix_table()
    _suggested_section()
