"""User-action logging to the `events` table (evidence of real use). Owner: Person D.

Never raises: logging must not break the feature that triggered it.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

from core.db import get_client


def log_event(event_type: str, detail: dict) -> None:
    """Insert an event row. event_type is prefixed by feature: "matrix_", "refs_", ..."""
    try:
        get_client().table("events").insert(
            {
                "event_type": event_type,
                "detail": json.dumps(detail, ensure_ascii=False, default=str),
                "created_at": datetime.now(UTC).isoformat(),
            }
        ).execute()
    except Exception:  # noqa: BLE001 — logging failures must not break features
        pass
