"""Auth hardening: WebSocket needs a token, writes need operator role, login is throttled,
unsafe settings refuse to start outside development."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.api.deps import AuthUser, get_current_user
from app.api.v1.routes.auth import login_throttle
from app.core.config import DEFAULT_SECRET_KEY, Settings, check_runtime_security
from app.main import app


@pytest.fixture()
def client():
    login_throttle.reset()
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    login_throttle.reset()


def _token(c, user="tsp.operator", pw="Operator@TS2026"):
    r = c.post("/api/v1/auth/login", json={"username": user, "password": pw})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def test_ws_rejects_missing_or_bad_token(client):
    for url in ("/ws/twin", "/ws/twin?token=not-a-jwt"):
        with pytest.raises(WebSocketDisconnect) as exc:
            with client.websocket_connect(url) as ws:
                ws.receive_text()
        assert exc.value.code == 1008


def test_ws_streams_with_valid_token(client):
    with client.websocket_connect(f"/ws/twin?token={_token(client)}") as ws:
        data = ws.receive_json()
    assert "zones" in data


def test_viewer_cannot_ack_or_simulate(client):
    app.dependency_overrides[get_current_user] = lambda: AuthUser(
        id=str(uuid.uuid4()), username="v", full_name="Viewer", role="viewer",
        organization="t", unit="t",
    )
    assert client.post("/api/v1/decisions/ack", json={"alert_id": "x", "action_type": "open_exit", "status": "accepted"}).status_code == 403
    assert client.post("/api/v1/simulation/what-if", json={"name": "t"}).status_code == 403
    assert client.post("/api/v1/reports/incident", json={}).status_code == 403
    assert client.post("/api/v1/risk/evaluate").status_code == 403


def test_login_throttled_after_repeated_failures(client):
    for _ in range(5):
        r = client.post("/api/v1/auth/login", json={"username": "tsp.operator", "password": "wrong-pass"})
        assert r.status_code == 401
    r = client.post("/api/v1/auth/login", json={"username": "tsp.operator", "password": "Operator@TS2026"})
    assert r.status_code == 429
    assert int(r.headers["Retry-After"]) > 0


def test_unsafe_settings_refused_outside_development():
    prod = Settings(environment="production", secret_key=DEFAULT_SECRET_KEY)
    with pytest.raises(RuntimeError):
        check_runtime_security(prod)
    ok = Settings(
        environment="production", secret_key="x" * 40, seed_demo_users=False, auth_required=True
    )
    assert check_runtime_security(ok) == []
    dev = Settings(environment="development", secret_key=DEFAULT_SECRET_KEY)
    assert check_runtime_security(dev)  # warnings only
