"""
MarkItDown Web Backend — FastAPI Application
"""

import asyncio
import json
import logging
from contextlib import suppress

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from .api.auth import router as auth_router
from .api.convert import router as convert_router
from .api.history import router as history_router
from .api.formats import router as formats_router
from .api.dashboard import router as dashboard_router
from .api.feedback import router as feedback_router
from .ws.manager import ws_manager
from .db.database import init_db, get_task_status
from .services.rate_limiter import init_rate_db
from .services.maintenance import cleanup_expired_data
from .security import AuthMiddleware, get_scope_client_ip, scope_auth
from .errors import install_error_handlers
from .config import (
    CLEANUP_INTERVAL_SECONDS,
    CORS_ALLOWED_ORIGINS,
    DOCS_ENABLED,
    WS_ALLOWED_ORIGINS,
    WS_IDLE_TIMEOUT_SECONDS,
    WS_MAX_MESSAGE_BYTES,
)

logger = logging.getLogger(__name__)
_cleanup_task: asyncio.Task | None = None

app = FastAPI(
    title="MarkItDown Web API",
    description="Convert any file to Markdown — powered by markitdown",
    version="0.1.0",
    docs_url="/docs" if DOCS_ENABLED else None,
    redoc_url="/redoc" if DOCS_ENABLED else None,
    openapi_url="/openapi.json" if DOCS_ENABLED else None,
)
install_error_handlers(app)

app.add_middleware(AuthMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(CORS_ALLOWED_ORIGINS),
    allow_credentials=bool(CORS_ALLOWED_ORIGINS),
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "X-Tenant-ID"],
)

app.include_router(auth_router, prefix="/api/v1/auth")
app.include_router(convert_router, prefix="/api/v1/convert")
app.include_router(history_router, prefix="/api/v1/history")
app.include_router(formats_router, prefix="/api/v1/formats")
app.include_router(dashboard_router, prefix="/api/v1/dashboard")
app.include_router(feedback_router, prefix="/api/v1/feedback")


async def _periodic_cleanup() -> None:
    while True:
        await asyncio.sleep(CLEANUP_INTERVAL_SECONDS)
        try:
            await asyncio.to_thread(cleanup_expired_data)
        except Exception:
            logger.exception("Failed to clean expired conversion data")


@app.on_event("startup")
async def startup():
    global _cleanup_task
    init_db()
    init_rate_db()
    await asyncio.to_thread(cleanup_expired_data)
    _cleanup_task = asyncio.create_task(_periodic_cleanup())


@app.on_event("shutdown")
async def shutdown():
    global _cleanup_task
    if _cleanup_task is not None:
        _cleanup_task.cancel()
        with suppress(asyncio.CancelledError):
            await _cleanup_task
        _cleanup_task = None


@app.get("/api/v1/health")
async def health():
    return {"status": "ok", "service": "markitdown-web"}


@app.websocket("/api/v1/ws/{task_id}")
async def websocket_endpoint(ws: WebSocket, task_id: str):
    origin = ws.headers.get("origin")
    if origin not in WS_ALLOWED_ORIGINS:
        await ws.close(code=1008)
        return

    auth = scope_auth(ws.scope)
    if auth is None or len(task_id) > 64:
        await ws.close(code=1008)
        return

    task = await asyncio.to_thread(get_task_status, task_id, tenant_id=auth.tenant_id)
    if not task:
        await ws.close(code=1008)
        return

    client_ip = get_scope_client_ip(ws.scope)
    connected = await ws_manager.connect(
        task_id,
        ws,
        owner_id=auth.tenant_id,
        user_id=auth.user_id,
        client_ip=client_ip,
    )
    if not connected:
        await ws.close(code=1013)
        return

    try:
        if task["status"] == "completed":
            await ws.send_text(
                json.dumps(
                    {
                        "event": "completed",
                        "task_id": task_id,
                        "length": task.get("markdown_length", 0),
                        "message": "转换已完成",
                    }
                )
            )
            await ws.close(code=1000)
            return
        if task["status"] == "failed":
            await ws.send_text(
                json.dumps(
                    {
                        "event": "failed",
                        "error": task.get("error_message", "未知错误"),
                        "message": "转换失败",
                    }
                )
            )
            await ws.close(code=1000)
            return
        if task["status"] == "processing":
            await ws.send_text(
                json.dumps(
                    {
                        "event": "connected",
                        "message": "已连接，等待转换进度...",
                    }
                )
            )

        while True:
            try:
                data = await asyncio.wait_for(
                    ws.receive_text(), timeout=WS_IDLE_TIMEOUT_SECONDS
                )
            except TimeoutError:
                await ws.close(code=1001)
                return
            if len(data.encode("utf-8")) > WS_MAX_MESSAGE_BYTES:
                await ws.close(code=1009)
                return
            if data == "ping":
                await ws.send_text(json.dumps({"event": "pong"}))
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("WebSocket connection failed")
        with suppress(Exception):
            await ws.close(code=1011)
    finally:
        ws_manager.disconnect(task_id, ws)
