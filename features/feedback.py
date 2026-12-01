"""Feature 3: Supervisor feedback tracker (logic only; the UI is ui/tab_feedback.py).
Owner: Person D."""

from __future__ import annotations

from datetime import UTC, datetime

from core import events, settings
from core.db import DBError, get_client, select_rows, update_rows, upsert_rows
from core.llm import chat_json
from core.text_utils import verify_quote
from features.feedback_schemas import FeedbackList

GENERAL = "General"


def _chapters() -> list[str]:
    """Parse the chapters setting ("1 Intro; 2 Lit Review") into a list."""
    raw = settings.get_setting("chapters", "") or ""
    return [part.strip() for part in raw.split(";") if part.strip()]


def _system_prompt(chapters: list[str], language: str) -> str:
    return (
        "You extract a supervisor's feedback comments into a checklist. "
        "For each distinct comment: chapter = the thesis chapter it concerns "
        f"(choose from: {', '.join(chapters)}, or '{GENERAL}' if none fits); "
        "comment = a VERBATIM excerpt copied exactly from the pasted text, "
        f"never paraphrased or translated; action = a short to-do written in {language}. "
        "Ignore greetings and small talk."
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
            {
                "role": "system",
                "content": _system_prompt(chapters + [GENERAL], settings.output_language()),
            },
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
    """Mark an item done/undone (done_at set or cleared) and log 'feedback_done'.

    An UPDATE, never an upsert: a stale checkbox for a deleted item must not
    bring the row back as a blank item."""
    update_rows(
        "feedback_items",
        {"done": done, "done_at": datetime.now(UTC).isoformat() if done else None},
        id=item_id,
    )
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
    """Edit an existing item's chapter/comment/action (UPDATE only)."""
    update_rows(
        "feedback_items",
        {"chapter": chapter, "comment": comment, "action": action},
        id=item_id,
    )


def delete_item(item_id: str) -> None:
    """Delete an item by id."""
    try:
        get_client().table("feedback_items").delete().eq("id", item_id).execute()
    except DBError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise DBError(f"Could not delete feedback item: {exc}") from exc
