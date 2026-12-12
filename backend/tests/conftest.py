"""Shared test setup: make sure the schema and demo venue exist before any test runs.

Without this, API tests that hit the database fail on a fresh checkout
("no such table: zones") and only pass once another run has created the DB.
"""

from __future__ import annotations

import asyncio
import os
import tempfile

import pytest

# Tests use their own throwaway database, never the developer's data/crowdpulse.db.
# (Set before any app module is imported, because settings are read at import time.)
_TEST_DB = os.path.join(tempfile.mkdtemp(prefix="crowdpulse-tests-"), "test.db")
os.environ.setdefault("DATABASE_URL", f"sqlite+aiosqlite:///{_TEST_DB}")
os.environ.setdefault("ENVIRONMENT", "test")


@pytest.fixture(scope="session", autouse=True)
def _init_database():
    from app.infrastructure.persistence.database import engine, init_db

    async def _setup():
        await init_db()
        await engine.dispose()

    asyncio.run(_setup())
    yield
