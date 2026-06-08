
from fastapi import APIRouter, Request

from ..db.database import get_dashboard_stats

router = APIRouter()


def _get_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@router.get("")
async def dashboard_stats(request: Request):
    ip = _get_ip(request)
    return get_dashboard_stats(client_ip=ip)
