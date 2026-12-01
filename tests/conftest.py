"""Shared test setup: no test may reach the real Supabase project.

Every module that imported `get_client` gets a stub that raises DBError, so the
fail-soft paths (cache, events, settings) stay silent and offline. Tests that need
a fake database still override these names in their own fixtures, which run after
this autouse fixture.
"""

from __future__ import annotations

import importlib

import pytest

import core.db
from core.db import DBError

REAL_GET_CLIENT = core.db.get_client  # for tests of get_client itself

_MODULES_WITH_GET_CLIENT = [
    "core.db",
    "core.cache",
    "core.events",
    "core.settings",
    "features.matrix",
    "features.ask",
    "features.feedback",
]


def _no_database():
    raise DBError("No database in tests (tests/conftest.py).")


@pytest.fixture(autouse=True)
def _offline_database(monkeypatch):
    for name in _MODULES_WITH_GET_CLIENT:
        module = importlib.import_module(name)
        if hasattr(module, "get_client"):
            monkeypatch.setattr(module, "get_client", _no_database)
    import core.settings

    core.settings.clear_cache()
    yield
    core.settings.clear_cache()
