"""Key/value settings backed by the `settings` table. Owner: Person D."""

from __future__ import annotations


def get_setting(key: str, default: str | None = None) -> str | None:
    """Read a setting value, or default if missing."""
    raise NotImplementedError("owner: D")


def set_setting(key: str, value: str) -> None:
    """Upsert a setting value."""
    raise NotImplementedError("owner: D")


def flag(name: str, default: bool = False) -> bool:
    """Read settings key "flag_<name>" ('true'/'false'). Used to show/hide tabs."""
    raise NotImplementedError("owner: D")
