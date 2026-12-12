"""Features brought over from the Crowdpulse_major snapshot (Dec 2026): tested what-if responses,
venue/profile editing, wider sparse-zone gate, night-frame brightening, busiest-moment zone counts."""

from __future__ import annotations

import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.ai.forecasting.zone_forecaster import ZoneGraphForecaster
from app.ai.risk.dcrs import DCRSEngine
from app.ai.risk.zone_metrics import build_zone_metrics
from app.ai.simulation.what_if import WhatIfSimulator
from app.api.v1.routes.auth import login_throttle
from app.domain.entities.crowd import SimulationScenario
from app.infrastructure.persistence.seed import DEMO_CAMERAS, DEMO_ZONES, VENUE_ID
from app.infrastructure.persistence.twin_store import twin_store
from app.main import app


def _load_demo_twin(density: float = 3.2):
    twin_store.load_venue({"id": str(VENUE_ID), "name": "t", "cameras": DEMO_CAMERAS,
                           "zones": [{k: (str(v) if k == "id" else v) for k, v in z.items()} for z in DEMO_ZONES]})
    for i, z in enumerate(twin_store.venue["zones"]):
        d = density if i == 0 else 0.8
        twin_store.set_zone_metrics(z["id"], build_zone_metrics(
            z["id"], timestamp=time.time(), count=int(d * 50), density=d,
            mean_speed=0.6, speed_samples=10, opposing_flow=0.2))


def test_what_if_tests_each_response_and_sorts_best_first():
    _load_demo_twin()
    sim = WhatIfSimulator(ZoneGraphForecaster(twin_store.adjacency()), DCRSEngine())
    res = sim.run(
        scenario=SimulationScenario(name="close A gates", close_exits=["Gate-A", "Gate-B"], horizon_minutes=10),
        base_metrics=twin_store.metrics,
        zone_meta=twin_store.zone_meta_by_id(),
    )
    assert res.predicted_peak_dcrs > res.baseline_peak_dcrs
    titles = [o["title"] for o in res.options]
    assert "Hold new entries" in titles
    assert any(t.startswith("Open a backup exit") for t in titles)
    assert any(t.startswith("Move 1 in 4 people") for t in titles)
    assert "Do all of these together" in titles
    peaks = [o["peak"] for o in res.options]
    assert peaks == sorted(peaks)
    # every tested response is no worse than doing nothing about the scenario
    assert all(p <= res.predicted_peak_dcrs + 0.01 for p in peaks)
    assert all("before" in z for z in res.zone_risks)
    twin_store.reset_all_to_no_data()


def test_sparse_zone_ignores_motion_and_exit_pressure_but_not_forecast():
    eng = DCRSEngine()
    m = build_zone_metrics(VENUE_ID, timestamp=time.time(), count=3, density=0.2,
                           mean_speed=0.3, speed_samples=10, abnormal_motion=0.9)
    m.exit_pressure = 1.5
    m.forecast_surge = 1.0
    f = eng.feature_vector(m)
    assert f["abnormal_motion"] == 0.0 and f["exit_pressure"] == 0.0
    assert f["forecast_surge"] == 1.0  # an empty zone about to fill still warns


def test_night_frame_is_brightened_only_when_really_dark():
    from app.ai.perception import density_counter as dc

    dim = np.full((8, 8, 3), 72, np.uint8)  # overcast daylight, e.g. crowded-square sample
    dark = np.full((8, 8, 3), 30, np.uint8)
    assert dim.mean() >= dc.DARK_MEAN
    assert dark.mean() < dc.DARK_MEAN
    assert dc._BRIGHTEN[30] > 30


@pytest.fixture()
def client():
    login_throttle.reset()
    with TestClient(app) as c:
        yield c
    login_throttle.reset()


def _auth(c, user, pw):
    r = c.post("/api/v1/auth/login", json={"username": user, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_admin_can_edit_venue_operator_cannot(client):
    op = _auth(client, "tsp.operator", "Operator@TS2026")
    venue = client.get("/api/v1/venues/demo", headers=op).json()
    zone = venue["zones"][0]
    body = {"name": "Temple Main Hall", "location": "Hyderabad",
            "zones": [{"id": zone["id"], "name": "East Queue", "area_m2": 450, "capacity": 900}]}
    assert client.patch("/api/v1/venues/demo", json=body, headers=op).status_code == 403
    admin = _auth(client, "tsp.admin", "Admin@TS2026")
    r = client.patch("/api/v1/venues/demo", json=body, headers=admin)
    assert r.status_code == 200, r.text
    saved = r.json()
    assert saved["name"] == "Temple Main Hall" and saved["location"] == "Hyderabad"
    z = next(x for x in saved["zones"] if x["id"] == zone["id"])
    assert z["name"] == "East Queue" and z["area_m2"] == 450 and z["capacity"] == 900
    assert client.patch("/api/v1/venues/demo", json={"zones": [{"id": zone["id"], "name": "x", "area_m2": 0, "capacity": 1}]},
                        headers=admin).status_code == 422
    # restore
    client.patch("/api/v1/venues/demo", json={"name": venue["name"], "location": "",
                 "zones": [{"id": zone["id"], "name": zone["name"], "area_m2": zone["area_m2"],
                            "capacity": zone["capacity"]}]}, headers=admin)


def test_user_can_edit_own_profile(client):
    h = _auth(client, "stadium.ops", "Stadium@TS2026")
    me = client.get("/api/v1/auth/me", headers=h).json()
    r = client.patch("/api/v1/auth/me", headers=h,
                     json={"full_name": "Ops Lead", "organization": "Temple Trust", "unit": "Control Room"})
    assert r.status_code == 200, r.text
    assert r.json()["organization"] == "Temple Trust"
    client.patch("/api/v1/auth/me", headers=h,
                 json={"full_name": me["full_name"], "organization": me["organization"], "unit": me["unit"]})


def test_zone_counts_add_up_to_people_seen_at_once():
    """Street clip case from the user: zone peaks 2+6+5+2 = 15, but only 8 people at once."""
    from app.application.use_cases.process_video import ProcessVideoUseCase

    summary = {
        "A": {"max_count": 2, "count_at_busiest": 1},
        "B": {"max_count": 6, "count_at_busiest": 1},
        "C": {"max_count": 5, "count_at_busiest": 5},
        "D": {"max_count": 2, "count_at_busiest": 0},
    }
    out = ProcessVideoUseCase._zone_counts_at_once(summary, 8)
    assert sum(out.values()) == 8
    assert out["D"] == 0  # a zone empty at that moment is never given people
    assert out["C"] >= 5
    # already consistent: unchanged
    assert ProcessVideoUseCase._zone_counts_at_once(summary, 7) == {"A": 1, "B": 1, "C": 5, "D": 0}
    # nobody in any zone: nothing invented
    empty = {k: {"count_at_busiest": 0} for k in "AB"}
    assert ProcessVideoUseCase._zone_counts_at_once(empty, 3) == {"A": 0, "B": 0}
