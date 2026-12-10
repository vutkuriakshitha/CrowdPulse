"""Operator decisions are stored even for alerts that only existed in memory."""

from __future__ import annotations

import time

from fastapi.testclient import TestClient

from app.ai.risk.zone_metrics import build_zone_metrics
from app.api.v1.routes.auth import login_throttle
from app.application.use_cases.evaluate_risk import EvaluateVenueRiskUseCase
from app.infrastructure.persistence.twin_store import twin_store
from app.main import app


def test_ack_on_live_alert_is_persisted_and_listed():
    login_throttle.reset()
    with TestClient(app) as c:
        tok = c.post("/api/v1/auth/login", json={"username": "tsp.operator", "password": "Operator@TS2026"}).json()["access_token"]
        h = {"Authorization": f"Bearer {tok}"}
        twin_store.reset_all_to_no_data()
        zid = twin_store.venue["zones"][0]["id"]
        twin_store.set_zone_metrics(
            zid,
            build_zone_metrics(zid, timestamp=time.time(), count=50, density=4.5, mean_speed=0.2,
                               speed_samples=20, opposing_flow=0.6),
        )
        res = EvaluateVenueRiskUseCase().execute(clear_alerts=True)  # live alert, not in DB yet
        alert = res["alerts"][0]
        action = alert["actions"][0]

        r = c.post("/api/v1/decisions/ack", headers=h,
                   json={"alert_id": alert["id"], "action_type": action["action_type"], "status": "accepted"})
        assert r.status_code == 200, r.text
        assert r.json()["persisted"] is True

        log = c.get("/api/v1/decisions/log", headers=h).json()["entries"]
        mine = [e for e in log if e["alert_id"] == alert["id"]]
        assert mine and mine[0]["decision"] == "accepted"
        assert mine[0]["operator"] == "tsp.operator"
        assert mine[0]["alert_status"] == "acknowledged"
        twin_store.reset_all_to_no_data()
