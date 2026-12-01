"""Ask tab (Feature 6). Owner: Person D.

Two strictly separate sections: the library answer (verified quotes from her
own papers) and — only when enabled and ticked — a web summary from Tavily
that is never mixed into the library answer (SPEC Section 10b).
"""

from __future__ import annotations

import streamlit as st

from core import settings
from core.schemas import WebResult
from features import ask
from features.web_search import WebSearchBudgetExceeded, tavily_search
from ui.components import empty_state, info_note, page_header, status_badge, status_text

PRIVACY_NOTICE = "Web search sends your query (not your files) to Tavily."
WEB_LANG_NOTE = (
    "Note: keyword search works best when the question uses the same language as the papers."
)


def render() -> None:
    page_header(
        "Ask my library",
        "Answers come only from your uploaded papers, with page citations.",
    )
    info_note(WEB_LANG_NOTE)

    question = st.text_area("Your question", height=80, key="ask_question")
    col_ask, col_web = st.columns([0.7, 0.3])
    with col_web:
        web_enabled = settings.flag("web_search_ask", default=False)
        also_web = st.checkbox(
            "Also search the web",
            value=False,
            disabled=not web_enabled,
            help=PRIVACY_NOTICE if web_enabled else "Disabled by the web_search_ask setting.",
        )
        if web_enabled:
            st.caption(PRIVACY_NOTICE)  # small print beside the control (a box wraps here)

    if not st.button("Ask", type="primary", disabled=not question.strip()):
        _render_history()
        return

    try:
        with st.spinner("Searching your papers…"):
            result = ask.answer_question(question)
    except Exception as exc:  # noqa: BLE001 — never crash the app
        st.error(f"Something went wrong: {exc}")
        return

    _render_library_answer(result)

    if also_web and web_enabled:
        st.divider()
        _render_web_section(question)

    _render_history()


def _render_library_answer(result: dict) -> None:
    st.subheader("From your library (verified quotes)")
    if result["insufficient"]:
        st.info(result["answer"])
        return
    st.markdown(result["answer"])
    for source in result["sources"]:
        year = source["year"] or "n.d."
        # Expander labels are plain text, so use the text form of the badge.
        label = f"{status_text(bool(source['verified']))} — {source['title']} ({year}), "
        with st.expander(f"{label}p. {source['page']}"):
            st.markdown(f"**Quote:** {source['quote']}")
            st.text(source["text"][:1200])


def _render_web_section(question: str) -> None:
    st.subheader("From the web (not verified — check sources before citing)")
    st.markdown(status_badge("web"), unsafe_allow_html=True)
    try:
        with st.spinner("Searching the web…"):
            results: list[WebResult] = tavily_search(question)
    except WebSearchBudgetExceeded:
        st.warning("Web search limit reached for today — try again tomorrow.")
        return
    except Exception as exc:  # noqa: BLE001
        st.error(f"Web search failed: {exc}")
        return
    if not results:
        empty_state("No web results found.")
        return
    try:
        from core.llm import chat_json
        from features.ask_schemas import WebSummary

        joined = "\n\n".join(
            f"[W{i}] {r.title} ({r.url}): {r.content}" for i, r in enumerate(results, 1)
        )
        summary = chat_json(
            [
                {
                    "role": "system",
                    "content": "Summarise ONLY the given web results. Every claim must cite "
                    "the result id like [W1]. Never add information that is not in the "
                    f"results. Write in {settings.output_language()}.",
                },
                {"role": "user", "content": f"Question: {question}\n\nResults:\n{joined}"},
            ],
            WebSummary,
        )
        st.markdown(summary.summary)
        for item in summary.claims:
            st.markdown(f"- {item}")
    except Exception as exc:  # noqa: BLE001
        st.error(f"Could not summarise web results: {exc}")


def _render_history() -> None:
    try:
        from core.db import get_client

        rows = (
            get_client()
            .table("qa_log")
            .select("question, answer, created_at")
            .order("created_at", desc=True)
            .limit(10)
            .execute()
            .data
            or []
        )
        if not rows:
            return
        st.divider()
        st.subheader("Previous questions")
        for row in rows:
            with st.expander(row["question"][:120]):
                st.caption(row.get("created_at", ""))
                st.markdown(row["answer"] or "")
    except Exception:  # noqa: BLE001 — history is best-effort
        pass
