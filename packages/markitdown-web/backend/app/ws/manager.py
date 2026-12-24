"""
WebSocket connection manager
"""

import asyncio
import json

from fastapi import WebSocket

from ..config import (
    WS_MAX_CONNECTIONS_PER_IP,
    WS_MAX_CONNECTIONS_PER_OWNER,
    WS_SEND_TIMEOUT_SECONDS,
)


class WSManager:
    def __init__(self):
        self.connections: dict[str, list[WebSocket]] = {}
        self._owners: dict[WebSocket, str] = {}
        self._ips: dict[WebSocket, str] = {}
        self._sessions: dict[WebSocket, str] = {}
        self._session_connections: dict[str, set[WebSocket]] = {}
        self._task_ids: dict[WebSocket, str] = {}
        self._owner_counts: dict[str, int] = {}
        self._ip_counts: dict[str, int] = {}

    def _reserve(self, owner_id: str, client_ip: str) -> bool:
        if (
            self._owner_counts.get(owner_id, 0) >= WS_MAX_CONNECTIONS_PER_OWNER
            or self._ip_counts.get(client_ip, 0) >= WS_MAX_CONNECTIONS_PER_IP
        ):
            return False
        self._owner_counts[owner_id] = self._owner_counts.get(owner_id, 0) + 1
        self._ip_counts[client_ip] = self._ip_counts.get(client_ip, 0) + 1
        return True

    def _release(self, ws: WebSocket) -> None:
        owner_id = self._owners.pop(ws, None)
        client_ip = self._ips.pop(ws, None)
        session_id = self._sessions.pop(ws, None)
        self._task_ids.pop(ws, None)
        if owner_id is not None:
            self._owner_counts[owner_id] -= 1
            if self._owner_counts[owner_id] <= 0:
                del self._owner_counts[owner_id]
        if client_ip is not None:
            self._ip_counts[client_ip] -= 1
            if self._ip_counts[client_ip] <= 0:
                del self._ip_counts[client_ip]
        if session_id is not None:
            sockets = self._session_connections.get(session_id)
            if sockets is not None:
                sockets.discard(ws)
                if not sockets:
                    del self._session_connections[session_id]

    async def connect(
        self,
        task_id: str,
        ws: WebSocket,
        *,
        owner_id: str,
        client_ip: str,
        session_id: str | None = None,
    ) -> bool:
        if not self._reserve(owner_id, client_ip):
            return False
        try:
            await ws.accept()
        except Exception:
            self._release(ws)
            raise
        self._owners[ws] = owner_id
        self._ips[ws] = client_ip
        self._task_ids[ws] = task_id
        if session_id:
            self._sessions[ws] = session_id
            self._session_connections.setdefault(session_id, set()).add(ws)
        self.connections.setdefault(task_id, []).append(ws)
        return True

    def disconnect(self, task_id: str, ws: WebSocket) -> None:
        connections = self.connections.get(task_id)
        if connections and ws in connections:
            connections.remove(ws)
            if not connections:
                del self.connections[task_id]
        self._release(ws)

    async def close_sessions(self, session_ids: list[str] | set[str]) -> None:
        """Close every WebSocket authenticated with one of these session ids."""
        targets: list[WebSocket] = []
        for session_id in set(session_ids):
            targets.extend(list(self._session_connections.get(session_id, ())))
        for ws in targets:
            task_id = self._task_ids.get(ws)
            if task_id is not None:
                self.disconnect(task_id, ws)
            else:
                self._release(ws)
            try:
                await asyncio.wait_for(ws.close(code=1008), timeout=1)
            except Exception:
                pass

    async def send(self, task_id: str, event: str, data: dict | None = None) -> None:
        connections = list(self.connections.get(task_id, ()))
        if not connections:
            return
        payload = {"event": event}
        if data:
            payload.update(data)
        message = json.dumps(payload)
        dead = []
        for ws in connections:
            try:
                await asyncio.wait_for(
                    ws.send_text(message), timeout=WS_SEND_TIMEOUT_SECONDS
                )
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(task_id, ws)
            try:
                await asyncio.wait_for(ws.close(code=1013), timeout=1)
            except Exception:
                pass


ws_manager = WSManager()
