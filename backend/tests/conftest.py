"""Shared test setup: make sure the schema and demo venue exist before any test runs.

Without this, API tests that hit the database fail on a fresh checkout
("no such table: zones") and only pass once another run has created the DB.
"""

from __future__ import annotations

import asyncio

import pytest


@pytest.fixture(scope="session", autouse=True)
def _init_database():
    from app.infrastructure.persistence.database import engine, init_db

    async def _setup():
        await init_db()
        await engine.dispose()

    asyncio.run(_setup())
    yield
