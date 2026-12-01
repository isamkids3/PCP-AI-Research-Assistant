"""Key/value settings backed by the `settings` table. Owner: Person D.

Reads go through a short per-key TTL cache so one Streamlit rerun does not make a
database round trip for every flag; set_setting() invalidates the key it writes.
"""

from __future__ import annotations

import time

from core.db import get_client

_TRUE = {"true", "1", "yes", "on"}
CACHE_TTL_S = 10.0
LANGUAGE_LABEL = {"EN": "English", "BM": "Bahasa Melayu"}

_MISSING = object()
_cache: dict[str, tuple[float, object]] = {}


def clear_cache() -> None:
    """Forget every cached setting (used after writes and by tests)."""
    _cache.clear()


def get_setting(key: str, default: str | None = None) -> str | None:
    """Read a setting value, or default if missing. Never raises."""
    hit = _cache.get(key)
    if hit is not None and time.monotonic() - hit[0] < CACHE_TTL_S:
        value = hit[1]
        return default if value is _MISSING else value  # type: ignore[return-value]
    try:
        response = get_client().table("settings").select("value").eq("key", key).limit(1).execute()
        rows = response.data or []
    except Exception:  # noqa: BLE001 — settings failures fall back to default (not cached)
        return default
    value = rows[0]["value"] if rows else _MISSING
    _cache[key] = (time.monotonic(), value)
    return default if value is _MISSING else value  # type: ignore[return-value]


def set_setting(key: str, value: str) -> None:
    """Upsert a setting value."""
    get_client().table("settings").upsert({"key": key, "value": value}).execute()
    _cache.pop(key, None)


def flag(name: str, default: bool = False) -> bool:
    """Read settings key "flag_<name>" ('true'/'false'). Used to show/hide tabs."""
    value = get_setting(f"flag_{name}")
    if value is None:
        return default
    return value.strip().lower() in _TRUE


def output_language_code() -> str:
    """The global output language code: 'EN' or 'BM' (default 'EN')."""
    code = (get_setting("language", "EN") or "EN").upper()
    return code if code in LANGUAGE_LABEL else "EN"


def output_language() -> str:
    """The global output language name for prompts: 'English' or 'Bahasa Melayu'."""
    return LANGUAGE_LABEL[output_language_code()]
