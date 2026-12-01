"""Cache helpers backed by the `cache` table. Owner: Person D."""

from __future__ import annotations


def cache_get(key: str) -> str | None:
    """Return the cached value for `key`, or None."""
    raise NotImplementedError("owner: D")


def cache_set(key: str, value: str) -> None:
    """Upsert `value` for `key` in the cache table."""
    raise NotImplementedError("owner: D")
