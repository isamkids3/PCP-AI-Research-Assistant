"""Feedback tab (Feature 3): paste → extract → chapter-grouped checklist. Owner: Person D."""

from __future__ import annotations

from html import escape

import streamlit as st

from features import feedback
from features.feedback import GENERAL
from ui.components import empty_state, page_header, status_badge

_EMPTY_MESSAGES = {
    "open": ("No open items.", "Everything is ticked off, or nothing has been extracted yet."),
    "done": ("No completed items yet.", "Tick an item's box when you have dealt with it."),
    "all": ("No feedback items yet.", "Paste your supervisor's comments above and press Extract."),
}


def render() -> None:
    page_header(
        "Feedback tracker",
        "Paste supervisor comments (an email or copied text) and turn them into a checklist.",
    )

    pasted = st.text_area("Supervisor feedback", height=200, key="feedback_pasted")
    if st.button("Extract", type="primary", disabled=not pasted.strip()):
        try:
            with st.spinner("Extracting feedback…"):
                items = feedback.extract_feedback(pasted)
            st.success(f"Extracted {len(items)} items.")
        except Exception as exc:  # noqa: BLE001 — never crash the app
            st.error(f"Something went wrong: {exc}")

    try:
        filter_mode = st.radio("Filter", ["open", "done", "all"], horizontal=True)
        items = feedback.list_items(filter_mode)
    except Exception as exc:  # noqa: BLE001
        st.error(f"Something went wrong: {exc}")
        return

    if not items:
        empty_state(*_EMPTY_MESSAGES.get(filter_mode, _EMPTY_MESSAGES["all"]))

    by_chapter = _group_by_chapter(items)
    _render_progress_bars(by_chapter)
    for chapter in sorted(by_chapter):
        st.subheader(chapter)
        for item in by_chapter[chapter]:
            _render_item(item)

    with st.expander("Add item manually"):
        _render_add_form()


def _group_by_chapter(items: list[dict]) -> dict[str, list[dict]]:
    by_chapter: dict[str, list[dict]] = {}
    for item in items:
        by_chapter.setdefault(item.get("chapter") or GENERAL, []).append(item)
    return by_chapter


def _render_progress_bars(by_chapter: dict[str, list[dict]]) -> None:
    for chapter in sorted(by_chapter):
        group = by_chapter[chapter]
        done = sum(1 for i in group if i.get("done"))
        st.caption(f"{chapter}: {done}/{len(group)} done")
        st.progress(done / len(group))


def _render_item(item: dict) -> None:
    item_id = str(item["id"])
    stored_done = bool(item.get("done"))
    col_check, col_body, col_edit = st.columns([0.08, 0.82, 0.10])
    with col_check:
        done = st.checkbox(
            "done",
            value=stored_done,
            key=f"done_{item_id}",
            label_visibility="collapsed",
        )
        if done != stored_done:
            try:
                feedback.set_done(item_id, done)
                st.rerun()  # only after a successful save
            except Exception as exc:  # noqa: BLE001
                # Put the checkbox back to the stored value: otherwise every rerun
                # would see the mismatch, retry the failing save and rerun forever.
                st.session_state[f"done_{item_id}"] = stored_done
                st.error(f"Could not save: {exc}")
    with col_body:
        # Verified = the comment was found word for word in the pasted text.
        # Comment/action come from the LLM or the user, so escape them before HTML.
        st.markdown(
            f"{status_badge(bool(item.get('verified')))} **{escape(item.get('comment') or '')}**",
            unsafe_allow_html=True,
        )
        st.markdown(f"&rarr; {escape(item.get('action') or '')}", unsafe_allow_html=True)
    with col_edit:
        if st.button("✎", key=f"edit_{item_id}", help="Edit"):
            st.session_state[f"editing_{item_id}"] = True
        if st.button("🗑", key=f"del_{item_id}", help="Delete"):
            try:
                feedback.delete_item(item_id)
                st.rerun()
            except Exception as exc:  # noqa: BLE001
                st.error(f"Could not delete: {exc}")
    if st.session_state.get(f"editing_{item_id}"):
        _render_edit_form(item)


def _render_edit_form(item: dict) -> None:
    item_id = str(item["id"])
    with st.form(f"edit_form_{item_id}"):
        st.text_input("Chapter", value=item.get("chapter") or "", key=f"ech_{item_id}")
        st.text_area("Comment", value=item.get("comment") or "", key=f"eco_{item_id}")
        st.text_area("Action", value=item.get("action") or "", key=f"eac_{item_id}")
        if st.form_submit_button("Save"):
            try:
                feedback.update_item(
                    item_id,
                    st.session_state[f"ech_{item_id}"],
                    st.session_state[f"eco_{item_id}"],
                    st.session_state[f"eac_{item_id}"],
                )
                st.session_state[f"editing_{item_id}"] = False
                st.rerun()
            except Exception as exc:  # noqa: BLE001
                st.error(f"Could not save: {exc}")
        if st.form_submit_button("Cancel"):
            st.session_state[f"editing_{item_id}"] = False
            st.rerun()


def _render_add_form() -> None:
    with st.form("add_form"):
        chapter = st.text_input("Chapter", key="ach")
        comment = st.text_area("Comment", key="aco")
        action = st.text_area("Action", key="aac")
        if st.form_submit_button("Add"):
            if not comment.strip():
                st.warning("Enter the comment text first.")
                return
            try:
                feedback.add_item(chapter.strip() or GENERAL, comment, action)
                st.rerun()
            except Exception as exc:  # noqa: BLE001
                st.error(f"Could not add: {exc}")
