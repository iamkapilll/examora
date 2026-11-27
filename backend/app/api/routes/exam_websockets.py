"""Cookie-authenticated student and administrator examination WebSockets."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import UTC, datetime
from uuid import UUID

import jwt
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import decode_access_token
from app.dependencies.auth import Database
from app.exams.attempts import admin_monitoring
from app.exams.realtime import (
    connections,
    publish_connection_status,
)
from app.models.examination import Examination, ExaminationAttempt
from app.models.user import User, UserRole

logger = logging.getLogger("examora.websocket")
router = APIRouter(tags=["examination real-time"])
MAX_MESSAGE_BYTES = 8192
HEARTBEAT_SECONDS = 20


def _origin_allowed(origin: str | None) -> bool:
    if not origin:
        return False
    allowed = {
        item.strip().rstrip("/")
        for item in get_settings().websocket_allowed_origins.split(",")
        if item.strip()
    }
    return origin.rstrip("/") in allowed


def _authenticate(websocket: WebSocket, database: Session) -> User | None:
    token = websocket.cookies.get("access_token")
    if not token:
        return None
    try:
        user_id = decode_access_token(token)
    except (jwt.InvalidTokenError, ValueError):
        return None
    user = database.scalar(select(User).where(User.id == user_id, User.is_active.is_(True)))
    return user


def _status_payload(attempt: ExaminationAttempt) -> dict[str, object]:
    return {
        "type": "connected",
        "attempt_id": str(attempt.id),
        "status": str(attempt.status),
        "expires_at": attempt.expires_at.replace(tzinfo=UTC).isoformat()
        if attempt.expires_at.tzinfo is None
        else attempt.expires_at.astimezone(UTC).isoformat(),
        "server_time": datetime.now(UTC).isoformat(),
    }


async def _accept_or_close(websocket: WebSocket, database: Session) -> User | None:
    if not _origin_allowed(websocket.headers.get("origin")):
        await websocket.close(code=4403, reason="Origin is not allowed.")
        return None
    user = _authenticate(websocket, database)
    if user is None:
        await websocket.close(code=4401, reason="Authentication required.")
        return None
    return user


async def _message_loop(
    websocket: WebSocket, database: Session, attempt_id: UUID | None, exam_id: UUID | None
):
    while True:
        try:
            raw = await asyncio.wait_for(websocket.receive_text(), timeout=HEARTBEAT_SECONDS)
        except TimeoutError:
            await websocket.send_json(
                {"type": "heartbeat", "server_time": datetime.now(UTC).isoformat()}
            )
            continue
        if len(raw.encode("utf-8")) > MAX_MESSAGE_BYTES:
            await websocket.close(code=1009, reason="Message exceeds the 8 KB limit.")
            return
        try:
            message = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            await websocket.send_json(
                {"type": "error", "detail": "Send a JSON heartbeat or sync request."}
            )
            continue
        if not isinstance(message, dict) or message.get("type") not in {"heartbeat", "sync"}:
            await websocket.send_json({"type": "error", "detail": "Unsupported WebSocket message."})
            continue
        if message["type"] == "heartbeat":
            await websocket.send_json(
                {"type": "heartbeat_ack", "server_time": datetime.now(UTC).isoformat()}
            )
            continue
        if attempt_id:
            attempt = database.get(ExaminationAttempt, attempt_id)
            if attempt is not None:
                await websocket.send_json(_status_payload(attempt))
        elif exam_id:
            await websocket.send_json(
                {
                    "type": "monitoring_snapshot",
                    "data": admin_monitoring(
                        database, exam_id, connections.connected_attempt_ids()
                    ),
                }
            )


@router.websocket("/ws/v1/exams/attempts/{attempt_id}")
async def student_attempt_socket(
    websocket: WebSocket, attempt_id: UUID, database: Database
) -> None:
    user = await _accept_or_close(websocket, database)
    if user is None:
        return
    attempt = database.scalar(
        select(ExaminationAttempt).where(
            ExaminationAttempt.id == attempt_id,
            ExaminationAttempt.student_id == user.id,
        )
    )
    if attempt is None:
        await websocket.close(code=4404, reason="Attempt not found.")
        return
    exam_id = attempt.examination_id
    await websocket.accept()
    connections.register_attempt(attempt.id, websocket)
    await websocket.send_json(_status_payload(attempt))
    await publish_connection_status(exam_id, attempt.id, True)
    try:
        await _message_loop(websocket, database, attempt.id, None)
    except WebSocketDisconnect:
        pass
    finally:
        connections.unregister(websocket)
        await publish_connection_status(exam_id, attempt.id, False)


@router.websocket("/ws/v1/admin/exams/{exam_id}/monitoring")
async def admin_exam_socket(websocket: WebSocket, exam_id: UUID, database: Database) -> None:
    user = await _accept_or_close(websocket, database)
    if user is None:
        return
    if user.role != UserRole.ADMIN:
        await websocket.close(code=4403, reason="Administrator access required.")
        return
    exam = database.get(Examination, exam_id)
    if exam is None:
        await websocket.close(code=4404, reason="Examination not found.")
        return
    await websocket.accept()
    connections.register_admin(exam.id, websocket)
    await websocket.send_json(
        jsonable_encoder({
            "type": "monitoring_snapshot",
            "data": admin_monitoring(database, exam.id, connections.connected_attempt_ids()),
        })
    )
    try:
        await _message_loop(websocket, database, None, exam.id)
    except WebSocketDisconnect:
        pass
    finally:
        connections.unregister(websocket)
