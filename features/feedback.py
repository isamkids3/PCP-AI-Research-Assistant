"""Feature 3: Supervisor feedback tracker. Owner: Person D."""

from __future__ import annotations

from datetime import UTC, datetime

import streamlit as st

from core import events, settings
from core.db import DBError, get_client, select_rows, upsert_rows
from core.llm import chat_json
from core.text_utils import verify_quote
from features.feedback_schemas import FeedbackList

GENERAL = "General"


def _chapters() -> list[str]:
    """Parse the chapters setting ("1 Intro; 2 Lit Review") into a list."""
    raw = settings.get_setting("chapters", "")
    return [part.strip() for part in raw.split(";") if part.strip()]


def _system_prompt(chapters: list[str]) -> str:
    return (
        "You extract a supervisor's feedback comments into a checklist. "
        "For each distinct comment: chapter = the thesis chapter it concerns "
        f"(choose from: {', '.join(chapters)}, or '{GENERAL}' if none fits); "
        "comment = a VERBATIM excerpt copied exactly from the pasted text, "
        "never paraphrased or translated; action = a short to-do written in "
        "the output language set by the user. Ignore greetings and small talk."
    )


def extract_feedback(text: str) -> list[dict]:
    """Extract feedback items from pasted text.

    Calls chat_json with FeedbackList (chapter list from the 'chapters' setting),
    verifies each comment against the pasted text (treated as page 1), saves
    the rows to feedback_items and logs 'feedback_extracted'.
    """
    chapters = _chapters()
    result = chat_json(
        [
            {"role": "system", "content": _system_prompt(chapters + [GENERAL])},
            {"role": "user", "content": text},
        ],
        FeedbackList,
    )
    rows: list[dict] = []
    for item in result.items:
        chapter = item.chapter if item.chapter in chapters else GENERAL
        verified, _actual = verify_quote(item.comment, {1: text}, 1)
        rows.append(
            {
                "chapter": chapter,
                "comment": item.comment,
                "action": item.action,
                "verified": verified,
                "done": False,
            }
        )
    if rows:
        upsert_rows("feedback_items", rows)
    events.log_event(
        "feedback_extracted",
        {"n_items": len(rows), "n_verified": sum(1 for r in rows if r["verified"])},
    )
    return rows


def list_items(filter_mode: str = "all") -> list[dict]:
    """List feedback items, newest first. filter_mode: 'open' | 'done' | 'all'."""
    rows = select_rows("feedback_items")
    rows.sort(key=lambda r: r.get("created_at") or "", reverse=True)
    if filter_mode == "open":
        return [r for r in rows if not r.get("done")]
    if filter_mode == "done":
        return [r for r in rows if r.get("done")]
    return rows


def set_done(item_id: str, done: bool) -> None:
    """Mark an item done/undone; sets done_at and logs 'feedback_done'."""
    row: dict = {"id": item_id, "done": done}
    if done:
        row["done_at"] = datetime.now(UTC).isoformat()
    upsert_rows("feedback_items", [row], on_conflict="id")
    events.log_event("feedback_done", {"item_id": item_id, "done": done})


def add_item(chapter: str, comment: str, action: str) -> None:
    """Manually add a feedback item (hand-entered comments count as verified)."""
    upsert_rows(
        "feedback_items",
        [
            {
                "chapter": chapter,
                "comment": comment,
                "action": action,
                "verified": True,
                "done": False,
            }
        ],
    )


def update_item(item_id: str, chapter: str, comment: str, action: str) -> None:
    """Edit an existing item's chapter/comment/action."""
    upsert_rows(
        "feedback_items",
        [{"id": item_id, "chapter": chapter, "comment": comment, "action": action}],
        on_conflict="id",
    )


def delete_item(item_id: str) -> None:
    """Delete an item by id."""
    try:
        get_client().table("feedback_items").delete().eq("id", item_id).execute()
    except DBError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise DBError(f"Could not delete feedback item: {exc}") from exc


def render() -> None:
    """Feedback tab UI: paste → extract → chapter-grouped checklist."""
    st.header("Feedback tracker")
    st.caption(
        "Paste supervisor comments (an email or copied text) and turn them into a checklist."
    )

    pasted = st.text_area("Supervisor feedback", height=200, key="feedback_pasted")
    if st.button("Extract", type="primary", disabled=not pasted.strip()):
        try:
            with st.spinner("Extracting feedback…"):
                items = extract_feedback(pasted)
            st.success(f"Extracted {len(items)} items.")
        except Exception as exc:  # noqa: BLE001 — never crash the app
            st.error(f"Something went wrong: {exc}")

    try:
        filter_mode = st.radio("Filter", ["open", "done", "all"], horizontal=True)
        items = list_items(filter_mode)
    except Exception as exc:  # noqa: BLE001
        st.error(f"Something went wrong: {exc}")
        return

    _render_progress_bars(items)
    by_chapter: dict[str, list[dict]] = {}
    for item in items:
        by_chapter.setdefault(item.get("chapter") or GENERAL, []).append(item)
    for chapter in sorted(by_chapter):
        st.subheader(chapter)
        for item in by_chapter[chapter]:
            _render_item(item)

    with st.expander("Add item manually"):
        _render_add_form()


def _render_progress_bars(items: list[dict]) -> None:
    by_chapter: dict[str, list[dict]] = {}
    for item in items:
        by_chapter.setdefault(item.get("chapter") or GENERAL, []).append(item)
    for chapter in sorted(by_chapter):
        group = by_chapter[chapter]
        done = sum(1 for i in group if i.get("done"))
        st.caption(f"{chapter}: {done}/{len(group)} done")
        st.progress(done / len(group))


def _render_item(item: dict) -> None:
    item_id = str(item["id"])
    verified = "✅" if item.get("verified") else "⚠️"
    col_check, col_body, col_edit = st.columns([0.08, 0.82, 0.10])
    with col_check:
        done = st.checkbox(
            "done",
            value=bool(item.get("done")),
            key=f"done_{item_id}",
            label_visibility="collapsed",
        )
        if done != bool(item.get("done")):
            try:
                set_done(item_id, done)
            except Exception as exc:  # noqa: BLE001
                st.error(f"Could not save: {exc}")
            st.rerun()
    with col_body:
        st.markdown(f"{verified} **{item.get('comment', '')}**")
        st.markdown(f"&rarr; {item.get('action', '')}")
    with col_edit:
        if st.button("✎", key=f"edit_{item_id}", help="Edit"):
            st.session_state[f"editing_{item_id}"] = True
        if st.button("🗑", key=f"del_{item_id}", help="Delete"):
            try:
                delete_item(item_id)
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
                update_item(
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
            if comment.strip():
                try:
                    add_item(chapter.strip() or GENERAL, comment, action)
                    st.rerun()
                except Exception as exc:  # noqa: BLE001
                    st.error(f"Could not add: {exc}")
