"""User-action logging to the `events` table (evidence of real use). Owner: Person D.

Errors are swallowed and printed to the console: logging must never break a feature.
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime

from core.db import get_client


def log_event(event_type: str, detail: dict) -> None:
    """Insert an event row. event_type is prefixed by feature: "matrix_", "refs_", ..."""
    try:
        get_client().table("events").insert(
            {
                "event_type": event_type,
                # A dict, not a JSON string: `detail` is jsonb, so detail->>'key' must work.
                # The dumps/loads round trip makes non-JSON values (UUIDs, dates) strings.
                "detail": json.loads(json.dumps(detail, ensure_ascii=False, default=str)),
                "created_at": datetime.now(UTC).isoformat(),
            }
        ).execute()
    except Exception as exc:  # noqa: BLE001 — logging failures must not break features
        print(f"[events] log_event({event_type!r}) failed: {exc}", file=sys.stderr)
