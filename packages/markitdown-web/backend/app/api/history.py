"""
History API routes (owner-isolated)
"""

import asyncio

from fastapi import APIRouter, Query, HTTPException, Request, Depends

from ..db.database import get_history, soft_delete_task
from ..models.schemas import HistoryResponse, HistoryItem
from ..security import AuthContext, require_permission
from ..services.maintenance import delete_task_artifacts

router = APIRouter()

_TERMINAL_TASK_STATUSES = frozenset({"completed", "failed"})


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
    status = await asyncio.to_thread(
        soft_delete_task, task_id, tenant_id=principal.tenant_id
    )
    if status is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    # Processing tasks still need their uploaded source file; removing it
    # would make the worker fail and release the quota slot being hidden.
    if status in _TERMINAL_TASK_STATUSES:
        await asyncio.to_thread(delete_task_artifacts, task_id)
    return {"ok": True}
