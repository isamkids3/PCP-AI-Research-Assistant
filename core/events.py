"""User-action logging to the `events` table (evidence of real use). Owner: Person D."""

from __future__ import annotations


def log_event(event_type: str, detail: dict) -> None:
    """Insert an event row. event_type is prefixed by feature: "matrix_", "refs_", ..."""
    raise NotImplementedError("owner: D")
