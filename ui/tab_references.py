"""Reference Checker tab (Feature 2). Owner: Person B."""

import streamlit as st

_STATUS_BADGE = {
    "verified": "✅ Verified",
    "mismatch": "❌ Mismatch",
    "possible_match": "❓ Possible match",
    "found_online": "🌐 Found online",
    "not_found": "⚠️ Not found",
    "issue": "✏️ Issue",
}


def _rows_table(rows: list[dict], kind: str) -> None:
    """Render one report category as a table with the problem + correct value."""
    if not rows:
        return
    st.markdown(f"**{_STATUS_BADGE.get(kind, kind)}** ({len(rows)})")
    for row in rows:
        matched = row.get("matched") or {}
        correct = matched.get("title") or ""
        if matched.get("year"):
            correct += f" ({matched['year']})"
        if matched.get("doi"):
            correct += f" — https://doi.org/{matched['doi']}"
        st.markdown(f"- {row.get('raw', '')[:200]}")
        if row.get("issue"):
            st.markdown(f"  - Issue: {row['issue']}")
        if correct:
            st.markdown(f"  - Correct value: {correct}")


def render() -> None:
    st.header("Reference Checker")
    st.caption("Checks a thesis chapter (.docx) against Crossref and OpenAlex.")

    uploaded = st.file_uploader("Upload a chapter (.docx)", type=["docx"])
    if uploaded is None:
        st.info("Upload a .docx chapter to check its references and in-text citations.")
        return

    if st.button("Run check", type="primary"):
        from features.references import check_document, run_check, summarize_report

        docx_bytes = uploaded.getvalue()
        with st.spinner("Checking references (LLM + Crossref/OpenAlex)..."):
            try:
                run_check(docx_bytes, uploaded.name, citation_style="APA7")
            except Exception as exc:  # never break the tab
                st.error(f"Something went wrong: {exc}")
                return
            report = check_document(docx_bytes)

        counts = summarize_report(report)
        cols = st.columns(len(counts))
        for col, (label, count) in zip(cols, counts.items()):
            col.metric(label.replace("_", " ").title(), count)

        st.divider()
        st.subheader("References")
        _rows_table([r for r in report["references"] if r["status"] == "verified"], "verified")
        for status in ("mismatch", "possible_match", "found_online", "not_found"):
            _rows_table([r for r in report["references"] if r["status"] == status], status)
        _rows_table(report["intext_missing_from_list"], "issue")
        _rows_table(report["list_not_cited"], "issue")
        _rows_table(report["format"], "issue")

        _download_excel(report, uploaded.name)


def _download_excel(report: dict, filename: str) -> None:
    """Build an Excel workbook of all report items and offer the download."""
    import io

    import pandas as pd

    frames = []
    for kind, rows in report.items():
        if rows:
            frames.append(pd.DataFrame([{**r, "kind": kind} for r in rows]))
    if not frames:
        st.info("No issues found — nothing to download.")
        return
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        pd.concat(frames, ignore_index=True).to_excel(writer, index=False, sheet_name="report")
    st.download_button(
        "Download Excel",
        data=buffer.getvalue(),
        file_name=f"{filename.rsplit('.', 1)[0]}_ref_check.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
