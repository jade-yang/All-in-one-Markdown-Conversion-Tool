"""
WebSocket connection manager
"""

import asyncio
import json

from fastapi import WebSocket

from ..config import (
    WS_MAX_CONNECTIONS_PER_IP,
    WS_MAX_CONNECTIONS_PER_OWNER,
    WS_MAX_CONNECTIONS_PER_USER,
    WS_SEND_TIMEOUT_SECONDS,
)


class WSManager:
    def __init__(self):
        self.connections: dict[str, list[WebSocket]] = {}
        self._owners: dict[WebSocket, str] = {}
        self._users: dict[WebSocket, str] = {}
        self._ips: dict[WebSocket, str] = {}
        self._owner_counts: dict[str, int] = {}
        self._user_counts: dict[str, int] = {}
        self._ip_counts: dict[str, int] = {}

    def _reserve(self, owner_id: str, user_id: str, client_ip: str) -> bool:
        # Tenant/user quotas are authoritative; the per-IP bucket is only a
        # secondary backstop for shared NAT/PoP addresses.
        if self._owner_counts.get(owner_id, 0) >= WS_MAX_CONNECTIONS_PER_OWNER:
            return False
        if self._user_counts.get(user_id, 0) >= WS_MAX_CONNECTIONS_PER_USER:
            return False
        if self._ip_counts.get(client_ip, 0) >= WS_MAX_CONNECTIONS_PER_IP:
            return False
        self._owner_counts[owner_id] = self._owner_counts.get(owner_id, 0) + 1
        self._user_counts[user_id] = self._user_counts.get(user_id, 0) + 1
        self._ip_counts[client_ip] = self._ip_counts.get(client_ip, 0) + 1
        return True

    def _release(self, ws: WebSocket) -> None:
        owner_id = self._owners.pop(ws, None)
        user_id = self._users.pop(ws, None)
        client_ip = self._ips.pop(ws, None)
        if owner_id is not None:
            self._owner_counts[owner_id] -= 1
            if self._owner_counts[owner_id] <= 0:
                del self._owner_counts[owner_id]
        if user_id is not None:
            self._user_counts[user_id] -= 1
            if self._user_counts[user_id] <= 0:
                del self._user_counts[user_id]
        if client_ip is not None:
            self._ip_counts[client_ip] -= 1
            if self._ip_counts[client_ip] <= 0:
                del self._ip_counts[client_ip]

    async def connect(
        self,
        task_id: str,
        ws: WebSocket,
        *,
        owner_id: str,
        client_ip: str,
        user_id: str | None = None,
    ) -> bool:
        effective_user_id = user_id if user_id is not None else owner_id
        if not self._reserve(owner_id, effective_user_id, client_ip):
            return False
        self._owners[ws] = owner_id
        self._users[ws] = effective_user_id
        self._ips[ws] = client_ip
        try:
            await ws.accept()
        except BaseException:
            # accept() may be cancelled (e.g. client disconnect during the
            # handshake). Roll back the reservation for all BaseExceptions,
            # not just Exception, so quota cannot leak.
            self._release(ws)
            raise
        self.connections.setdefault(task_id, []).append(ws)
        return True

    def disconnect(self, task_id: str, ws: WebSocket) -> None:
        connections = self.connections.get(task_id)
        if connections and ws in connections:
            connections.remove(ws)
            if not connections:
                del self.connections[task_id]
        self._release(ws)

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
