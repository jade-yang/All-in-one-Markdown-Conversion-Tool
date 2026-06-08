
from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()


class FeedbackRequest(BaseModel):
    message: str
    page: str = "/"


@router.post("")
async def submit_feedback(req: FeedbackRequest):
    # TODO: Connect to feedback storage (DB, external service, etc.)
    print(f"[FEEDBACK] page={req.page} message={req.message[:100]}")
    return {"ok": True}
