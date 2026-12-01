"""Discover tab (Feature 5: snowballing). Owner: Person C.

Pick seed papers (uploaded papers with a DOI), set depth and max candidates,
run the snowball graph with a live progress log, review the results table and
accept/reject candidates. Accepted suggestions go into `papers` with
source='suggested', status='accepted' (they then appear in the Library tab).
Also renders the graph's Mermaid diagram."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import features.snowball as snowball
from core import db

PRIVACY_NOTICE = "Web search sends your query (not your files) to Tavily."


def _seed_papers() -> list[dict]:
    """Library papers (uploaded or accepted suggestions) with a DOI or OpenAlex id."""
    try:
        papers = db.list_papers()
    except Exception:
        st.warning("Could not load the library — is the database configured?")
        return []
    return [
        paper
        for paper in papers
        if paper.get("status") != "rejected" and (paper.get("doi") or paper.get("openalex_id"))
    ]


def _already_in_library(candidate: dict) -> dict | None:
    """The existing papers row with the candidate's DOI or OpenAlex id, if any."""
    doi = (candidate.get("doi") or "").lower()
    openalex_id = (candidate.get("openalex_id") or "").lower()
    for paper in db.list_papers():
        if doi and (paper.get("doi") or "").lower() == doi:
            return paper
        if openalex_id and (paper.get("openalex_id") or "").lower() == openalex_id:
            return paper
    return None


def _save_decision(candidate: dict, status: str) -> None:
    """Save an accepted ('accepted') or rejected ('rejected') candidate in papers
    (source='suggested'). Rejected papers are remembered, so later snowball runs
    skip them; a paper already in the library is never inserted twice."""
    try:
        existing = _already_in_library(candidate)
        if existing is not None:
            st.info(f"Already in your library (status: {existing.get('status')}).")
            return
        db.insert_paper(
            {
                "title": candidate.get("title"),
                "authors": None,
                "year": candidate.get("year"),
                "doi": candidate.get("doi"),
                "openalex_id": candidate.get("openalex_id"),
                "language": "OTHER",
                "source": "suggested",
                "status": status,
                "suggestion_reason": candidate.get("reason"),
                "filename": None,
            }
        )
        if status == "accepted":
            st.success("Added to the library as a suggestion.")
        else:
            st.info("Rejected — it will be skipped in future runs.")
    except Exception as exc:  # noqa: BLE001
        st.error(f"Could not save your decision: {exc}")


def _show_mermaid_diagram() -> None:
    """The graph's Mermaid diagram (useful for the demo)."""
    with st.expander("How it works (graph diagram)", expanded=False):
        try:
            mermaid = snowball.get_mermaid_diagram()
            st.markdown("```mermaid\n" + mermaid + "\n```")
        except Exception as exc:
            st.info(f"Diagram unavailable: {exc}")


def _results_table(results: list[dict]) -> None:
    """The results table with title, year, DOI link, OA link, direction, decision, reason."""
    if not results:
        st.info("No candidates found.")
        return
    df = pd.DataFrame(results)
    show = df[
        [
            c
            for c in (
                "title",
                "year",
                "doi",
                "oa_url",
                "direction",
                "seed_title",
                "depth",
                "decision",
                "reason",
            )
            if c in df.columns
        ]
    ]
    st.dataframe(show, use_container_width=True)


def _accept_reject_buttons(results: list[dict]) -> None:
    """Accept / Reject buttons for include and uncertain candidates."""
    actionable = [c for c in results if c.get("decision") in ("include", "uncertain")]
    if not actionable:
        return
    st.subheader("Review suggestions")
    st.caption(
        "Accept adds the paper to your library as a suggestion "
        "(no matrix extraction until you upload the PDF)."
    )
    for candidate in actionable:
        col1, col2, col3 = st.columns([5, 1, 1])
        title = candidate.get("title", "?")
        decision = candidate.get("decision", "?")
        label = f"{title} ({candidate.get('year', '?')}) — {decision}"
        col1.write(label)
        if col2.button("Accept", key=f"accept-{candidate.get('openalex_id')}"):
            _save_decision(candidate, "accepted")
        if col3.button("Reject", key=f"reject-{candidate.get('openalex_id')}"):
            _save_decision(candidate, "rejected")


def render() -> None:
    """The Discover tab: seeds, parameters, run, live log, results, accept/reject."""
    st.header("Discover — citation chasing (snowballing)")

    seeds_available = _seed_papers()
    if not seeds_available:
        st.info("Upload papers with DOIs in the Library tab first, then come back here.")
        _show_mermaid_diagram()
        return

    with st.form("snowball_params"):
        selected = st.multiselect(
            "Seed papers (uploaded papers with a DOI)",
            options=range(len(seeds_available)),
            format_func=lambda i: (
                f"{seeds_available[i].get('title', '?')} ({seeds_available[i].get('year', '?')})"
            ),
        )
        max_depth = st.number_input(
            "Max depth (how many hops to follow includes)", min_value=1, max_value=2, value=1
        )
        max_candidates = st.number_input(
            "Max candidates to screen", min_value=1, max_value=50, value=30
        )
        submitted = st.form_submit_button("Run", type="primary")
        st.caption(PRIVACY_NOTICE)

    if submitted:
        chosen_seeds = [seeds_available[i] for i in selected]
        if not chosen_seeds:
            st.warning("Pick at least one seed paper.")
            return
        log_box = st.empty()
        progress_lines: list[str] = []

        def on_update(update: dict) -> None:
            progress_lines.extend(
                line
                for lines in (v.get("log", []) for v in update.values() if isinstance(v, dict))
                for line in lines
            )
            log_box.text_area(
                "Progress", value="\n".join(progress_lines), height=220, disabled=True
            )

        with st.spinner("Running the snowball graph…"):
            try:
                result = snowball.run_snowball(
                    chosen_seeds,
                    max_depth=int(max_depth),
                    max_candidates=int(max_candidates),
                    on_update=on_update,
                )
            except Exception as exc:
                st.error(f"Something went wrong while snowballing: {exc}")
                return
        st.session_state["snowball_results"] = result["results"]
        st.session_state["snowball_log"] = result["log"]

    results = st.session_state.get("snowball_results", [])
    if results:
        log = st.session_state.get("snowball_log", [])
        if log:
            st.text_area("Progress log", value="\n".join(log), height=220, disabled=True)
        st.subheader(f"Results ({len(results)} candidates)")
        _results_table(results)
        _accept_reject_buttons(results)
    _show_mermaid_diagram()
