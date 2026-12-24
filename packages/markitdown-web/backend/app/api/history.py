"""
History API routes (owner-isolated)
"""

import asyncio

from fastapi import APIRouter, Query, HTTPException, Request, Depends

from ..db.database import get_history, delete_task
from ..models.schemas import HistoryResponse, HistoryItem
from ..security import AuthContext, require_permission
from ..services.maintenance import delete_task_artifacts

router = APIRouter()


@router.get("")
async def list_history(
    request: Request,
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    format: str = Query(None),
    principal: AuthContext = Depends(require_permission("conversion:read")),
):
    items, total = await asyncio.to_thread(
        get_history,
        tenant_id=principal.tenant_id,
        page=page,
        limit=limit,
        fmt=format,
    )
    return HistoryResponse(
        items=[HistoryItem(**item) for item in items],
        total=total,
        page=page,
        limit=limit,
    )


@router.delete("/{task_id}")
async def remove_history(
    request: Request,
    task_id: str,
    principal: AuthContext = Depends(require_permission("conversion:delete")),
):
    if not await asyncio.to_thread(
        delete_task, task_id, tenant_id=principal.tenant_id
    ):
        raise HTTPException(status_code=404, detail="任务不存在")
    await asyncio.to_thread(delete_task_artifacts, task_id)
    return {"ok": True}
