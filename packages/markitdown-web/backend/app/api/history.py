"""
History API routes (IP-isolated)
"""

from fastapi import APIRouter, Query, HTTPException, Request

from ..db.database import get_history, delete_task
from ..models.schemas import HistoryResponse, HistoryItem

router = APIRouter()


def _get_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@router.get("")
async def list_history(
    request: Request,
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    format: str = Query(None),
):
    ip = _get_ip(request)
    items, total = get_history(client_ip=ip, page=page, limit=limit, fmt=format)
    return HistoryResponse(
        items=[HistoryItem(**item) for item in items],
        total=total,
        page=page,
        limit=limit,
    )


@router.delete("/{task_id}")
async def remove_history(request: Request, task_id: str):
    ip = _get_ip(request)
    delete_task(task_id, client_ip=ip)
    return {"ok": True}
