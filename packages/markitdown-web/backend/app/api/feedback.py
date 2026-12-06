
import logging

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from ..security import AuthContext, require_permission

logger = logging.getLogger(__name__)

router = APIRouter()


class FeedbackRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    page: str = Field("/", max_length=200)


@router.post("")
async def submit_feedback(
    req: FeedbackRequest,
    request: Request,
    principal: AuthContext = Depends(require_permission("feedback:write")),
):
    # TODO: Connect to feedback storage (DB, external service, etc.)
    logger.info(
        "Feedback submitted tenant_id=%s user_id=%s page_length=%d message_length=%d",
        principal.tenant_id,
        principal.user_id,
        len(req.page),
        len(req.message),
    )
    return {"ok": True}
