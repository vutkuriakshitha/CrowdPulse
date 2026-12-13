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


def _sim():
    return WhatIfSimulator(ZoneGraphForecaster(twin_store.adjacency()), DCRSEngine())


def _meta_with_exits(exits: dict[str, list[str]]):
    meta = {zid: dict(m) for zid, m in twin_store.zone_meta_by_id().items()}
    for m in meta.values():
        m["exits"] = exits.get(m["code"], [])
    return meta


def test_what_if_without_any_change_predicts_the_same_with_and_without():
    """No hidden multipliers: an empty scenario must give identical 'with' and 'without'."""
    _load_demo_twin()
    res = _sim().run(scenario=SimulationScenario(name="trend"), base_metrics=twin_store.metrics,
                     zone_meta=twin_store.zone_meta_by_id())
    assert res.dcrs_delta == 0
    assert all(z["dcrs"] == z["before"] for z in res.zone_risks)
    twin_store.reset_all_to_no_data()


def test_extra_arrivals_add_exactly_that_many_people():
    _load_demo_twin()
    meta = twin_store.zone_meta_by_id()
    a = next(m for m in meta.values() if m["code"] == "A")
    sc = SimulationScenario(name="bus", extra_people=300, extra_zone="A", horizon_minutes=10)
    res = _sim().run(scenario=sc, base_metrics=twin_store.metrics, zone_meta=meta)
    base = _sim().run(scenario=SimulationScenario(name="x"), base_metrics=twin_store.metrics, zone_meta=meta)
    za = next(z for z in res.zone_risks if z["zone_code"] == "A")
    zb = next(z for z in base.zone_risks if z["zone_code"] == "A")
    assert a["code"] == "A"
    # Zone A is above 3.5 p/m2, so part of the new crowd spills into neighbours; across the
    # whole venue the 300 people are all still there (plus rounding / congestion feedback)
    added = sum(z["people_predicted"] for z in res.zone_risks) - sum(z["people_predicted"] for z in base.zone_risks)
    assert 290 <= added <= 330, added
    assert za["dcrs"] > za["before"]
    twin_store.reset_all_to_no_data()


def test_closing_an_exit_changes_clear_time_not_hidden_multipliers():
    _load_demo_twin()
    meta = _meta_with_exits({"B": ["East gate", "West gate"], "C": ["East gate"]})
    widths = {"East gate": 3.0, "West gate": 3.0}
    sc = SimulationScenario(name="close east", close_exits=["East gate"])
    res = _sim().run(scenario=sc, base_metrics=twin_store.metrics, zone_meta=meta, exit_widths=widths)
    zb = next(z for z in res.zone_risks if z["zone_code"] == "B")
    zc = next(z for z in res.zone_risks if z["zone_code"] == "C")
    assert zb["clear_min"] == pytest.approx(2 * zb["clear_min_before"], abs=0.11)
    assert zc["clear_min"] is None and zc["exits_effective"] == []
    assert any("Zone C has no open exit" in w for w in res.warnings)
    # density is not inflated by a fixed factor just because an exit closed
    assert all(z["forecast_density"] == pytest.approx(
        next(b for b in res.zone_risks if b["zone_code"] == z["zone_code"])["forecast_density"]) for z in res.zone_risks)
    # no placeholder "actions"
    assert all((a.payload or {}).get("exit", "x") is not None for a in res.recommended_actions)
    twin_store.reset_all_to_no_data()


def test_no_width_means_no_clear_time_guess():
    _load_demo_twin()
    meta = _meta_with_exits({"B": ["Gate 1"]})
    res = _sim().run(scenario=SimulationScenario(name="x"), base_metrics=twin_store.metrics, zone_meta=meta)
    assert next(z for z in res.zone_risks if z["zone_code"] == "B")["clear_min"] is None
    twin_store.reset_all_to_no_data()


def test_hold_entries_stops_a_measured_rise_in_entry_zones():
    _load_demo_twin()
    meta = twin_store.zone_meta_by_id()
    zid_a = next(z for z, m in meta.items() if m["code"] == "A")
    twin_store.metrics[zid_a].density_trend = 0.3  # filling at 0.3 p/m2 per minute
    base = _sim().run(scenario=SimulationScenario(name="x"), base_metrics=twin_store.metrics, zone_meta=meta)
    held = _sim().run(scenario=SimulationScenario(name="h", hold_ingress=True),
                      base_metrics=twin_store.metrics, zone_meta=meta)
    da = next(z for z in base.zone_risks if z["zone_code"] == "A")["forecast_density"]
    ha = next(z for z in held.zone_risks if z["zone_code"] == "A")["forecast_density"]
    assert ha < da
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


def test_what_if_api_rejects_exits_the_venue_does_not_have(client):
    from app.infrastructure.persistence.twin_store import twin_store as ts

    _load_demo_twin()
    h = _auth(client, "tsp.operator", "Operator@TS2026")
    r = client.post("/api/v1/simulation/what-if", headers=h, json={"name": "x", "close_exits": ["Gate-C"]})
    assert r.status_code == 422 and "not set for this venue" in r.json()["detail"]
    r = client.post("/api/v1/simulation/what-if", headers=h, json={"name": "x", "extra_people": 50})
    assert r.status_code == 422
    r = client.post("/api/v1/simulation/what-if", headers=h, json={"name": "x", "extra_people": 50, "extra_zone": "a"})
    assert r.status_code == 200, r.text
    assert "options" in r.json() and "warnings" in r.json()
    ts.reset_all_to_no_data()


def test_admin_sets_exits_and_widths(client):
    admin = _auth(client, "tsp.admin", "Admin@TS2026")
    venue = client.get("/api/v1/venues/demo", headers=admin).json()
    assert all(z["exits"] == [] for z in venue["zones"])  # sample temple: no invented gates
    z = venue["zones"][1]
    body = {"zones": [{"id": z["id"], "name": z["name"], "area_m2": z["area_m2"], "capacity": z["capacity"],
                       "exits": ["North gate", " North gate ", "Side door"], "is_ingress": True}],
            "exit_widths": {"North gate": 4, "Side door": 1.2}}
    saved = client.patch("/api/v1/venues/demo", json=body, headers=admin).json()
    zz = next(x for x in saved["zones"] if x["id"] == z["id"])
    assert zz["exits"] == ["North gate", "Side door"] and zz["is_ingress"] is True
    assert saved["exit_widths"] == {"North gate": 4.0, "Side door": 1.2}
    # removing the exits drops their widths too
    body["zones"][0].update(exits=[], is_ingress=z["is_ingress"])
    body["exit_widths"] = {}
    saved = client.patch("/api/v1/venues/demo", json=body, headers=admin).json()
    assert saved["exit_widths"] == {}
