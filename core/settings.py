"""Key/value settings backed by the `settings` table. Owner: Person D."""

from __future__ import annotations

from core.db import get_client

_TRUE = {"true", "1", "yes", "on"}


def get_setting(key: str, default: str | None = None) -> str | None:
    """Read a setting value, or default if missing. Never raises."""
    try:
        response = get_client().table("settings").select("value").eq("key", key).limit(1).execute()
        rows = response.data or []
        return rows[0]["value"] if rows else default
    except Exception:  # noqa: BLE001 — settings failures fall back to default
        return default


def set_setting(key: str, value: str) -> None:
    """Upsert a setting value."""
    get_client().table("settings").upsert({"key": key, "value": value}).execute()


def flag(name: str, default: bool = False) -> bool:
    """Read settings key "flag_<name>" ('true'/'false'). Used to show/hide tabs."""
    value = get_setting(f"flag_{name}")
    if value is None:
        return default
    return value.strip().lower() in _TRUE
