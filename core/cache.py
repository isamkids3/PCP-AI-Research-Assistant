"""Cache helpers backed by the `cache` table. Owner: Person D.

Never raises: a cache miss or DB problem just returns None / does nothing,
so caching can't break a feature. Entries older than CACHE_MAX_AGE_DAYS are
treated as misses (and overwritten by the next cache_set).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from core.db import get_client

CACHE_MAX_AGE_DAYS = 30


def cache_get(key: str) -> str | None:
    """Return the cached value for `key`, or None (missing, expired or DB error)."""
    cutoff = (datetime.now(UTC) - timedelta(days=CACHE_MAX_AGE_DAYS)).isoformat()
    try:
        response = (
            get_client()
            .table("cache")
            .select("value")
            .eq("key", key)
            .gte("created_at", cutoff)
            .limit(1)
            .execute()
        )
        rows = response.data or []
        return rows[0]["value"] if rows else None
    except Exception:  # noqa: BLE001 — cache failures must not break features
        return None


def cache_set(key: str, value: str) -> None:
    """Upsert `value` for `key` in the cache table (refreshing its timestamp)."""
    try:
        get_client().table("cache").upsert(
            {"key": key, "value": value, "created_at": datetime.now(UTC).isoformat()}
        ).execute()
    except Exception:  # noqa: BLE001 — best effort
        pass


def cache_get_json(key: str) -> object | None:
    """Return a JSON-decoded cached value, or None on miss/bad JSON."""
    raw = cache_get(key)
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return None


def cache_set_json(key: str, value: object) -> None:
    """JSON-encode and cache `value`."""
    cache_set(key, json.dumps(value, ensure_ascii=False))
