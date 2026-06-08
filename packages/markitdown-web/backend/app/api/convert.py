"""
Conversion API routes
"""

import uuid
from pathlib import Path
from fastapi import APIRouter, UploadFile, File, HTTPException, BackgroundTasks, Request
from fastapi.responses import FileResponse

from ..config import UPLOAD_DIR, RESULTS_DIR, MAX_FILE_SIZE_BYTES, ALLOWED_EXTENSIONS
from ..models.schemas import ConvertUrlRequest, TaskResponse
from ..db.database import get_task
from ..services.convert_service import convert_service
from ..services.rate_limiter import check_rate_limit, record_conversion, get_ip_limits

router = APIRouter()


def _get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@router.post("/file", status_code=202)
async def convert_file_endpoint(
    request: Request,
    file: UploadFile = File(...),
    background_tasks: BackgroundTasks = None,
):
    ip = _get_client_ip(request)

    # Rate limit check
    allowed, reason = check_rate_limit(ip)
    if not allowed:
        raise HTTPException(status_code=429, detail=reason)

    ext = Path(file.filename).suffix.lower()

    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的文件格式: {ext}。支持的格式: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )

    contents = await file.read()

    if len(contents) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"文件过大，最大支持 50MB",
        )

    record_conversion(ip)

    task_id = str(uuid.uuid4())
    file_path = UPLOAD_DIR / f"{task_id}{ext}"
    file_path.write_bytes(contents)

    background_tasks.add_task(
        convert_service.convert_file,
        file_path=file_path,
        original_filename=file.filename,
        task_id=task_id,
        file_size=len(contents),
        client_ip=ip,
    )

    return TaskResponse(
        task_id=task_id,
        status="processing",
        filename=file.filename,
        file_size=len(contents),
        detected_format=ext,
    )


@router.post("/url", status_code=202)
async def convert_url_endpoint(
    request: Request,
    req: ConvertUrlRequest,
    background_tasks: BackgroundTasks = None,
):
    ip = _get_client_ip(request)
    task_id = str(uuid.uuid4())

    background_tasks.add_task(
        convert_service.convert_url,
        url=req.url,
        task_id=task_id,
        client_ip=ip,
    )

    return TaskResponse(
        task_id=task_id,
        status="processing",
        source_url=req.url,
    )


@router.get("/limits")
async def get_limits(request: Request):
    ip = _get_client_ip(request)
    return get_ip_limits(ip)


@router.get("/{task_id}")
async def get_conversion_status(request: Request, task_id: str):
    ip = _get_client_ip(request)
    task = get_task(task_id, client_ip=ip)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    return TaskResponse(
        task_id=task["task_id"],
        status=task["status"],
        filename=task.get("filename"),
        source_url=task.get("source_url"),
        file_size=task.get("file_size"),
        detected_format=task.get("detected_format"),
        markdown_preview=task.get("markdown_preview"),
        markdown_full=task.get("markdown_full"),
        markdown_length=task.get("markdown_length"),
        created_at=task.get("created_at"),
        completed_at=task.get("completed_at"),
        error_message=task.get("error_message"),
    )


@router.get("/{task_id}/download")
async def download_result(request: Request, task_id: str):
    ip = _get_client_ip(request)
    task = get_task(task_id, client_ip=ip)
    if not task or task["status"] != "completed":
        raise HTTPException(status_code=404, detail="结果不可用")

    result_file = RESULTS_DIR / f"{task_id}.md"
    if not result_file.exists():
        raise HTTPException(status_code=404, detail="结果文件不存在")

    filename = task.get("filename", "converted")
    download_name = Path(filename).stem + ".md"

    return FileResponse(
        path=str(result_file),
        filename=download_name,
        media_type="text/markdown",
    )


@router.get("/limits")
async def get_limits(request: Request):
    ip = _get_client_ip(request)
    return get_ip_limits(ip)
