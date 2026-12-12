"""Live twin stream. Requires the same control-room JWT as the REST API.

Browsers cannot set headers on a WebSocket, so pass the token as ``/ws/twin?token=<jwt>``.
"""

import asyncio
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status
from sqlalchemy import select

from app.application.use_cases.evaluate_risk import EvaluateVenueRiskUseCase
from app.core.config import settings
from app.core.security import decode_access_token
from app.infrastructure.persistence.database import SessionLocal
from app.infrastructure.persistence.models import UserModel

logger = logging.getLogger(__name__)
twin_ws_router = APIRouter()


async def _ws_user_ok(token: str | None) -> bool:
    if not settings.auth_required:
        return True
    if not token:
        return False
    try:
        payload = decode_access_token(token)
    except Exception:  # noqa: BLE001
        return False
    username = payload.get("sub")
    if not username:
        return False
    async with SessionLocal() as session:
        user = (
            await session.execute(select(UserModel).where(UserModel.username == username))
        ).scalar_one_or_none()
    return bool(user and user.is_active)


@twin_ws_router.websocket("/ws/twin")
async def twin_ws(websocket: WebSocket):
    if not await _ws_user_ok(websocket.query_params.get("token")):
        # 1008 = policy violation; the stream is closed before any data is sent
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Authentication required")
        return
    await websocket.accept()
    uc = EvaluateVenueRiskUseCase()
    try:
        while True:
            payload = uc.execute()
            await websocket.send_text(json.dumps(payload, default=str))
            await asyncio.sleep(3)
    except WebSocketDisconnect:
        return
