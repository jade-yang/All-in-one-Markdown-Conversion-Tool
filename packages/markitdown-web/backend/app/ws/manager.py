"""
WebSocket connection manager
"""

import json
from fastapi import WebSocket


class WSManager:
    def __init__(self):
        self.connections: dict[str, list[WebSocket]] = {}

    async def connect(self, task_id: str, ws: WebSocket):
        await ws.accept()
        if task_id not in self.connections:
            self.connections[task_id] = []
        self.connections[task_id].append(ws)

    def disconnect(self, task_id: str, ws: WebSocket):
        if task_id in self.connections:
            self.connections[task_id].remove(ws)
            if not self.connections[task_id]:
                del self.connections[task_id]

    async def send(self, task_id: str, event: str, data: dict = None):
        if task_id not in self.connections:
            return
        payload = {"event": event}
        if data:
            payload.update(data)
        message = json.dumps(payload)
        dead = []
        for ws in self.connections[task_id]:
            try:
                await ws.send_text(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(task_id, ws)


ws_manager = WSManager()
