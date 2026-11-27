"""Process-local WebSocket registry; PostgreSQL remains the durable source of truth."""

from __future__ import annotations

import asyncio
import threading
from collections import defaultdict
from uuid import UUID

from fastapi import WebSocket
from fastapi.encoders import jsonable_encoder


class ConnectionRegistry:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._attempt_clients: dict[UUID, set[WebSocket]] = defaultdict(set)
        self._exam_admin_clients: dict[UUID, set[WebSocket]] = defaultdict(set)
        self._send_locks: dict[WebSocket, asyncio.Lock] = {}

    def register_attempt(self, attempt_id: UUID, websocket: WebSocket) -> None:
        with self._lock:
            self._attempt_clients[attempt_id].add(websocket)
            self._send_locks[websocket] = asyncio.Lock()

    def register_admin(self, exam_id: UUID, websocket: WebSocket) -> None:
        with self._lock:
            self._exam_admin_clients[exam_id].add(websocket)
            self._send_locks[websocket] = asyncio.Lock()

    def unregister(self, websocket: WebSocket) -> None:
        with self._lock:
            for client_map in (self._attempt_clients, self._exam_admin_clients):
                for key in list(client_map):
                    client_map[key].discard(websocket)
                    if not client_map[key]:
                        client_map.pop(key, None)
            self._send_locks.pop(websocket, None)

    def connected_attempt_ids(self) -> set[str]:
        with self._lock:
            return {str(key) for key, clients in self._attempt_clients.items() if clients}

    def _targets(self, attempt_id: UUID | None, exam_id: UUID | None) -> list[WebSocket]:
        with self._lock:
            targets: set[WebSocket] = set()
            if attempt_id:
                targets.update(self._attempt_clients.get(attempt_id, set()))
            if exam_id:
                targets.update(self._exam_admin_clients.get(exam_id, set()))
            return list(targets)

    async def broadcast(
        self,
        message: dict[str, object],
        *,
        attempt_id: UUID | None = None,
        exam_id: UUID | None = None,
    ) -> None:
        for websocket in self._targets(attempt_id, exam_id):
            with self._lock:
                send_lock = self._send_locks.get(websocket)
            if send_lock is None:
                continue
            try:
                async with send_lock:
                    await websocket.send_json(jsonable_encoder(message))
            except Exception:
                self.unregister(websocket)


connections = ConnectionRegistry()


async def publish_attempt_update(
    exam_id: UUID, attempt_id: UUID, status: str, expires_at: str | None, submitted_at: str | None
) -> None:
    message: dict[str, object] = {
        "type": "attempt_status",
        "attempt_id": str(attempt_id),
        "status": status,
        "expires_at": expires_at,
        "submitted_at": submitted_at,
    }
    await connections.broadcast(message, attempt_id=attempt_id, exam_id=exam_id)


async def publish_proctoring_event(
    exam_id: UUID, attempt_id: UUID, event: dict[str, object]
) -> None:
    await connections.broadcast(
        {
            "type": "proctoring_event",
            "attempt_id": str(attempt_id),
            "event": event,
        },
        exam_id=exam_id,
    )


async def publish_connection_status(exam_id: UUID, attempt_id: UUID, connected: bool) -> None:
    await connections.broadcast(
        {
            "type": "connection_status",
            "attempt_id": str(attempt_id),
            "status": "connected" if connected else "disconnected",
        },
        exam_id=exam_id,
    )
