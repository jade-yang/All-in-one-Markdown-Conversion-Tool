import asyncio

from fastapi import APIRouter, Request, Depends

from ..db.database import get_dashboard_stats
from ..security import AuthContext, require_permission

router = APIRouter()


@router.get("")
async def dashboard_stats(
    request: Request,
    principal: AuthContext = Depends(require_permission("dashboard:read")),
):
    return await asyncio.to_thread(get_dashboard_stats, tenant_id=principal.tenant_id)
