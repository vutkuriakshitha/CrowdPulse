"""Decision queue APIs — GB recommendations + Accept/Dismiss (Day 14)."""

from __future__ import annotations

import logging
import time
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.decision.ml_recommender import get_action_recommender
from app.api.deps import AuthUser, require_operator
from app.infrastructure.persistence.database import get_db
from app.infrastructure.persistence.models import AlertModel, DecisionModel, ZoneModel
from app.infrastructure.persistence.repository import upsert_alerts
from app.infrastructure.persistence.twin_store import twin_store

router = APIRouter()
logger = logging.getLogger(__name__)


class ActionStatusUpdate(BaseModel):
    alert_id: str
    action_type: str
    status: str = Field(..., pattern="^(accepted|dismissed|executed)$")


def _apply_status(alert: dict, body: ActionStatusUpdate, user: AuthUser) -> dict | None:
    for a in alert.get("actions") or []:
        if a.get("action_type") != body.action_type:
            continue
        a["status"] = body.status
        a["acked_by"] = user.username
        a["acked_by_name"] = user.full_name
        a["acked_at"] = time.time()
        return a
    return None


def _sync_decision_store(alert: dict) -> dict:
    aid = str(alert["id"])
    for d in twin_store.decisions:
        if d.get("alert_id") == aid:
            d["actions"] = alert.get("actions") or []
            d["rationale"] = alert.get("rationale") or ""
            d["zone_code"] = alert.get("zone_code")
            return d
    row = {
        "alert_id": aid,
        "zone_code": alert.get("zone_code"),
        "actions": alert.get("actions") or [],
        "rationale": alert.get("rationale") or "",
    }
    twin_store.decisions.insert(0, row)
    return row


@router.get("/recommender/status")
async def recommender_status():
    """Day 11 — Gradient Boosting recommender health + feature importances."""
    rec = get_action_recommender()
    return rec.status()


@router.get("")
async def list_decisions(limit: int = 20):
    return twin_store.decisions[:limit]


@router.post("/ack")
async def ack_action(
    body: ActionStatusUpdate,
    user: AuthUser = Depends(require_operator),
    db: AsyncSession = Depends(get_db),
):
    """Accept or dismiss a recommended action (control-room operator)."""
    alert = next((a for a in twin_store.alerts if str(a.get("id")) == body.alert_id), None)
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found in decision queue")

    updated = _apply_status(alert, body, user)
    if not updated:
        raise HTTPException(status_code=404, detail="Action not found on this alert")

    decision = _sync_decision_store(alert)

    try:
        alert_uuid = UUID(body.alert_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid alert_id") from exc

    # Every operator decision is stored. If the alert came from live polling or a batch
    # and is not in the database yet, it is stored first (this used to be skipped).
    persisted = False
    try:
        await upsert_alerts(db, [alert])
        db_alert = await db.get(AlertModel, alert_uuid)
        if db_alert is not None:
            if body.status == "accepted":
                db_alert.status = "acknowledged"
            elif body.status == "dismissed":
                db_alert.status = "dismissed"
        db.add(
            DecisionModel(
                id=uuid4(),
                alert_id=alert_uuid,
                rationale=f"{body.status} {body.action_type} by {user.username}: {alert.get('rationale') or ''}",
                actions=[
                    {
                        **(updated or {}),
                        "decision": body.status,
                        "operator": user.username,
                        "operator_name": user.full_name,
                    }
                ],
            )
        )
        await db.commit()
        persisted = True
    except Exception:  # noqa: BLE001
        logger.exception("Could not persist decision for alert %s", body.alert_id)
        await db.rollback()

    return {
        "ok": True,
        "persisted": persisted,
        "action": updated,
        "alert": alert,
        "decision": decision,
        "operator": {"username": user.username, "full_name": user.full_name, "role": user.role},
    }


@router.get("/log")
async def decision_log(limit: int = 50, db: AsyncSession = Depends(get_db)):
    """Audit trail: every accepted / dismissed / executed action, newest first, from the DB."""
    limit = max(1, min(int(limit), 500))
    rows = (
        await db.execute(
            select(DecisionModel, AlertModel, ZoneModel)
            .join(AlertModel, AlertModel.id == DecisionModel.alert_id)
            .join(ZoneModel, ZoneModel.id == AlertModel.zone_id, isouter=True)
            .order_by(DecisionModel.created_at.desc())
            .limit(limit)
        )
    ).all()
    out = []
    for d, a, z in rows:
        act = (d.actions or [{}])[0] if d.actions else {}
        out.append(
            {
                "id": str(d.id),
                "created_at": d.created_at.isoformat() if d.created_at else None,
                "alert_id": str(a.id),
                "zone_code": z.code if z else (a.explanation or {}).get("zone_code"),
                "alert_dcrs": a.dcrs,
                "alert_band": a.band,
                "alert_status": a.status,
                "action_type": act.get("action_type"),
                "action_title": act.get("title"),
                "decision": act.get("decision"),
                "operator": act.get("operator"),
                "operator_name": act.get("operator_name"),
                "trigger": (act.get("payload") or {}).get("trigger"),
            }
        )
    return {"entries": out, "count": len(out)}
