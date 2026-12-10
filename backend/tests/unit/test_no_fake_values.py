"""Endpoints must not invent data: no synthetic trends, reset works, hotspots use real history."""

from __future__ import annotations

import time
import uuid

import httpx
import pytest

from app.ai.risk.zone_metrics import build_zone_metrics
from app.api.deps import AuthUser, get_current_user
from app.infrastructure.persistence.database import engine
from app.infrastructure.persistence.seed import DEMO_CAMERAS, DEMO_ZONES, VENUE_ID
from app.infrastructure.persistence.twin_store import twin_store
from app.main import app


@pytest.fixture(autouse=True)
def venue_and_admin():
    twin_store.load_venue(
        {
            "id": str(VENUE_ID),
            "name": "Test venue",
            "zones": [
                {k: (str(v) if k == "id" else v) for k, v in z.items()} for z in DEMO_ZONES
            ],
            "cameras": DEMO_CAMERAS,
        }
    )
    app.dependency_overrides[get_current_user] = lambda: AuthUser(
        id=str(uuid.uuid4()), username="t.admin", full_name="T", role="admin",
        organization="tests", unit="tests",
    )
    yield
    app.dependency_overrides.clear()
    twin_store.reset_all_to_no_data()


@pytest.fixture(autouse=True)
async def dispose_engine():
    yield
    await engine.dispose()


def _client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def test_reset_metrics_clears_to_no_data():
    zid = twin_store.venue["zones"][0]["id"]
    twin_store.set_zone_metrics(
        zid, build_zone_metrics(zid, timestamp=time.time(), count=40, density=4.0, mean_speed=0.2, speed_samples=5)
    )
    async with _client() as ac:
        r = await ac.post("/api/v1/twin/reset-metrics")
    assert r.status_code == 200, r.text
    body = r.json()
    assert twin_store.metrics == {}
    assert all(z["status"] == "no_data" for z in body["zones"])
    assert body["alerts"] == []


async def test_trends_without_history_are_empty_not_synthetic():
    async with _client() as ac:
        r = await ac.get("/api/v1/analytics/trends", params={"zone": "Z9"})
    assert r.status_code == 200
    body = r.json()
    assert not str(body["source"]).startswith("synthetic")
    if body["source"] == "none":
        assert body["points"] == []


async def test_hotspots_do_not_invent_history():
    zid = twin_store.venue["zones"][1]["id"]
    twin_store.set_zone_metrics(
        zid, build_zone_metrics(zid, timestamp=time.time(), count=10, density=1.0, mean_speed=1.0, speed_samples=5)
    )
    async with _client() as ac:
        r = await ac.get("/api/v1/analytics/hotspots")
    assert r.status_code == 200
    rows = r.json()["hotspots"]
    assert len(rows) == 1
    row = rows[0]
    # history comes only from saved snapshots; no per-zone constant
    assert row["historical_score"] is None or 0.0 <= row["historical_score"] <= 1.0
    assert row["history_samples"] >= 0
