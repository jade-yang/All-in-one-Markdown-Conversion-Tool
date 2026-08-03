"""
MarkItDown Web Backend — FastAPI Application
"""

import json
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from .api.convert import router as convert_router
from .api.history import router as history_router
from .api.formats import router as formats_router
from .api.dashboard import router as dashboard_router
from .api.feedback import router as feedback_router
from .ws.manager import ws_manager
from .db.database import init_db, get_task_status
from .services.rate_limiter import init_rate_db

app = FastAPI(
    title="MarkItDown Web API",
    description="Convert any file to Markdown — powered by markitdown",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    # V-02 fix: 收紧 CORS 为白名单源，禁止 allow_origins=["*"] + allow_credentials=True 的危险组合。
    # 生产源 + 本地开发源。新增域名时在此追加。若前后端同源部署（nginx 反代），可整体移除该中间件。
    allow_origins=[
        "https://markdown.906100.xyz",   # 生产
        "http://localhost:5173",          # 本地 Vite dev
        "http://127.0.0.1:5173",          # 本地 Vite dev (IP)
        "http://localhost:8080",          # 本地 docker compose
        "http://127.0.0.1:8080",          # 本地 docker compose (IP)
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(convert_router, prefix="/api/v1/convert")
app.include_router(history_router, prefix="/api/v1/history")
app.include_router(formats_router, prefix="/api/v1/formats")
app.include_router(dashboard_router, prefix="/api/v1/dashboard")
app.include_router(feedback_router, prefix="/api/v1/feedback")


@app.on_event("startup")
async def startup():
    init_db()
    init_rate_db()


@app.get("/api/v1/health")
async def health():
    return {"status": "ok", "service": "markitdown-web"}


@app.websocket("/api/v1/ws/{task_id}")
async def websocket_endpoint(ws: WebSocket, task_id: str):
    await ws_manager.connect(task_id, ws)

    # Send current state immediately on connect (for late joiners)
    task = get_task_status(task_id)
    if task:
        if task["status"] == "completed":
            await ws.send_text(json.dumps({
                "event": "completed",
                "task_id": task_id,
                "length": task.get("markdown_length", 0),
                "message": "转换已完成",
            }))
            ws_manager.disconnect(task_id, ws)
            return
        elif task["status"] == "failed":
            await ws.send_text(json.dumps({
                "event": "failed",
                "error": task.get("error_message", "未知错误"),
                "message": "转换失败",
            }))
            ws_manager.disconnect(task_id, ws)
            return
        elif task["status"] == "processing":
            await ws.send_text(json.dumps({
                "event": "connected",
                "message": "已连接，等待转换进度...",
            }))

    try:
        while True:
            data = await ws.receive_text()
            # Handle client ping
            if data == "ping":
                await ws.send_text(json.dumps({"event": "pong"}))
    except WebSocketDisconnect:
        ws_manager.disconnect(task_id, ws)
    except Exception:
        ws_manager.disconnect(task_id, ws)
