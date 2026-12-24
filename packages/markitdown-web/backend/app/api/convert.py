"""
Conversion API routes
"""

import asyncio
import codecs
import os
import uuid
from pathlib import Path
from typing import BinaryIO

from fastapi import (
    APIRouter,
    UploadFile,
    File,
    HTTPException,
    BackgroundTasks,
    Request,
    Depends,
)
from fastapi.responses import FileResponse

from ..config import (
    ALLOWED_EXTENSIONS,
    MAX_FILE_SIZE_BYTES,
    RESULT_SLICE_MAX_CHARS,
    RESULTS_DIR,
    UPLOAD_CHUNK_SIZE,
    UPLOAD_DIR,
)
from ..models.schemas import ConvertUrlRequest, TaskResponse, TaskStatusResponse
from ..db.database import get_task_status
from ..services.convert_service import convert_service
from ..services.rate_limiter import get_tenant_limits, reserve_conversion
from ..services.submission_limiter import (
    SubmissionRateLimited,
    consume_submission,
)
from ..services.upload_validation import UploadValidationError, validate_upload_content
from ..security import AuthContext, get_client_ip, require_permission

router = APIRouter()


class UploadTooLargeError(ValueError):
    pass


def _consume_submit_attempt(tenant_id: str) -> None:
    try:
        consume_submission(tenant_id)
    except SubmissionRateLimited as exc:
        raise HTTPException(
            status_code=429,
            detail=exc.message,
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc


def _quota_limited(reason: str, reservation) -> HTTPException:
    retry_after = getattr(reservation, "retry_after", None)
    if not isinstance(retry_after, int) or retry_after < 1:
        retry_after = 1
    return HTTPException(
        status_code=429,
        detail=reason,
        headers={"Retry-After": str(retry_after)},
    )


def _validate_url(url: str) -> str:
    """Reject forbidden URLs before queuing; the downloader rechecks every hop."""
    from ..services.safe_http import SafeUrlError, validate_url_syntax

    try:
        validate_url_syntax(url)
    except SafeUrlError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return url


def _save_upload_stream(
    source: BinaryIO, destination: Path, max_bytes: int, chunk_size: int
) -> int:
    """Spool an upload to disk without ever holding the whole file in memory."""
    total = 0
    with destination.open("wb") as output:
        while True:
            chunk = source.read(chunk_size)
            if not chunk:
                return total
            total += len(chunk)
            if total > max_bytes:
                raise UploadTooLargeError
            output.write(chunk)


def _read_content_slice(path: Path, offset: int, limit: int) -> dict:
    """Read a bounded UTF-8 character slice using byte offsets for O(slice) I/O."""
    max_bytes = limit * 4 + 4
    content: list[str] = []
    characters = 0
    bytes_read = 0
    next_offset = offset
    decoder = codecs.getincrementaldecoder("utf-8")()
    with path.open("rb") as handle:
        file_size = os.fstat(handle.fileno()).st_size
        if offset > file_size:
            return {
                "content": "",
                "offset": offset,
                "next_offset": file_size,
                "length": 0,
            }
        handle.seek(offset)
        while characters < limit and bytes_read < max_bytes:
            chunk_start = offset + bytes_read
            raw = handle.read(min(64 * 1024, max_bytes - bytes_read))
            if not raw:
                next_offset = chunk_start
                break
            bytes_read += len(raw)
            text = decoder.decode(raw)
            remaining = limit - characters
            if len(text) > remaining:
                kept = text[:remaining]
                content.append(kept)
                characters += len(kept)
                next_offset = chunk_start + len(kept.encode("utf-8"))
                break
            content.append(text)
            characters += len(text)
            next_offset = chunk_start + len(raw)
    return {
        "content": "".join(content),
        "offset": offset,
        "next_offset": next_offset,
        "length": characters,
    }


@router.post("/file", status_code=202)
async def convert_file_endpoint(
    request: Request,
    file: UploadFile = File(...),
    background_tasks: BackgroundTasks = None,
    principal: AuthContext = Depends(require_permission("conversion:create")),
):
    ip = get_client_ip(request)
    tenant_id = principal.tenant_id
    _consume_submit_attempt(tenant_id)
    filename = file.filename or "upload"
    ext = Path(filename).suffix.lower()

    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的文件格式: {ext}。支持的格式: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )

    task_id = str(uuid.uuid4())
    temporary_path = UPLOAD_DIR / f".{task_id}.upload"
    file_path = UPLOAD_DIR / f"{task_id}{ext}"
    try:
        try:
            file_size = await asyncio.to_thread(
                _save_upload_stream,
                file.file,
                temporary_path,
                MAX_FILE_SIZE_BYTES,
                UPLOAD_CHUNK_SIZE,
            )
        except UploadTooLargeError as exc:
            raise HTTPException(
                status_code=413,
                detail=f"文件过大，最大支持 {MAX_FILE_SIZE_BYTES // (1024 * 1024)}MB",
            ) from exc
        try:
            await asyncio.to_thread(validate_upload_content, temporary_path, ext)
        except UploadValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        await asyncio.to_thread(os.replace, temporary_path, file_path)
    finally:
        temporary_path.unlink(missing_ok=True)

    # Reserve only after the upload passed format/size/content validation so
    # rejected files never consume tenant quota.
    try:
        reservation = await asyncio.to_thread(
            reserve_conversion,
            tenant_id,
            task_id=task_id,
            created_by=principal.user_id,
            client_ip=ip,
            filename=filename,
            file_size=file_size,
            detected_format=ext,
        )
    except BaseException:
        file_path.unlink(missing_ok=True)
        raise
    allowed, reason = reservation
    if not allowed:
        file_path.unlink(missing_ok=True)
        raise _quota_limited(reason, reservation)

    background_tasks.add_task(
        convert_service.convert_file,
        file_path=file_path,
        original_filename=filename,
        task_id=task_id,
        file_size=file_size,
        tenant_id=tenant_id,
        created_by=principal.user_id,
        client_ip=ip,
    )

    return TaskResponse(
        task_id=task_id,
        status="processing",
        filename=filename,
        file_size=file_size,
        detected_format=ext,
    )


@router.post("/url", status_code=202)
async def convert_url_endpoint(
    request: Request,
    req: ConvertUrlRequest,
    background_tasks: BackgroundTasks = None,
    principal: AuthContext = Depends(require_permission("conversion:create")),
):
    ip = get_client_ip(request)
    tenant_id = principal.tenant_id
    _consume_submit_attempt(tenant_id)

    # Validate syntax before consuming quota so invalid URLs are free.
    safe_url = await asyncio.to_thread(_validate_url, req.url)
    task_id = str(uuid.uuid4())
    reservation = await asyncio.to_thread(
        reserve_conversion,
        tenant_id,
        task_id=task_id,
        created_by=principal.user_id,
        client_ip=ip,
        source_url=safe_url,
    )
    allowed, reason = reservation
    if not allowed:
        raise _quota_limited(reason, reservation)

    background_tasks.add_task(
        convert_service.convert_url,
        url=safe_url,
        task_id=task_id,
        tenant_id=tenant_id,
        created_by=principal.user_id,
        client_ip=ip,
    )

    return TaskResponse(
        task_id=task_id,
        status="processing",
        source_url=safe_url,
    )


@router.get("/limits")
async def get_limits(
    principal: AuthContext = Depends(require_permission("conversion:read")),
):
    return await asyncio.to_thread(get_tenant_limits, principal.tenant_id)


@router.get("/{task_id}", response_model=TaskStatusResponse)
async def get_conversion_status(
    request: Request,
    task_id: str,
    principal: AuthContext = Depends(require_permission("conversion:read")),
):
    task = await asyncio.to_thread(
        get_task_status, task_id, tenant_id=principal.tenant_id
    )
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    download_url = None
    if task["status"] == "completed" and (RESULTS_DIR / f"{task_id}.md").is_file():
        download_url = f"/api/v1/convert/{task_id}/download"

    return TaskStatusResponse(
        task_id=task["task_id"],
        status=task["status"],
        filename=task.get("filename"),
        source_url=task.get("source_url"),
        file_size=task.get("file_size"),
        detected_format=task.get("detected_format"),
        markdown_length=task.get("markdown_length"),
        created_at=task.get("created_at"),
        completed_at=task.get("completed_at"),
        error_message=task.get("error_message"),
        error_code=task.get("error_code"),
        error_stage=task.get("error_stage"),
        http_status=task.get("http_status"),
        duration_ms=task.get("duration_ms"),
        page_title=task.get("page_title"),
        download_url=download_url,
    )


@router.get("/{task_id}/download")
async def download_result(
    request: Request,
    task_id: str,
    principal: AuthContext = Depends(require_permission("conversion:read")),
):
    task = await asyncio.to_thread(
        get_task_status, task_id, tenant_id=principal.tenant_id
    )
    if not task or task["status"] != "completed":
        raise HTTPException(status_code=404, detail="结果不可用")

    result_file = RESULTS_DIR / f"{task_id}.md"
    if not result_file.exists():
        raise HTTPException(status_code=404, detail="结果文件不存在")

    filename = task.get("filename") or "converted"
    download_name = Path(filename).stem + ".md"

    return FileResponse(
        path=str(result_file),
        filename=download_name,
        media_type="text/markdown",
    )


@router.get("/{task_id}/content")
def get_content_slice(
    request: Request,
    task_id: str,
    offset: int = 0,
    limit: int = 200_000,
    principal: AuthContext = Depends(require_permission("conversion:read")),
):
    """Return a bounded UTF-8 slice without reading the whole result file."""
    task = get_task_status(task_id, tenant_id=principal.tenant_id)
    if not task or task["status"] != "completed":
        raise HTTPException(status_code=404, detail="结果不可用")

    result_file = RESULTS_DIR / f"{task_id}.md"
    if not result_file.exists():
        raise HTTPException(status_code=404, detail="结果文件不存在")
    if offset < 0 or limit < 1 or limit > RESULT_SLICE_MAX_CHARS:
        raise HTTPException(status_code=400, detail="无效的 offset/limit")

    try:
        payload = _read_content_slice(result_file, offset, limit)
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail="offset 不在 UTF-8 字符边界") from exc
    total = task.get("markdown_length")
    if total is None and result_file.stat().st_size <= 400 * 1024:
        # Legacy/small results may predate markdown_length. Keep this fallback
        # bounded; large files must never be read just to compute a total.
        total = len(result_file.read_text(encoding="utf-8"))
    payload["total"] = total or 0
    return payload
