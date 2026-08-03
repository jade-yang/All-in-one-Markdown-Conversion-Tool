"""
Conversion API routes
"""

import ipaddress
import socket
import uuid
from pathlib import Path
from urllib.parse import urlparse
from fastapi import APIRouter, UploadFile, File, HTTPException, BackgroundTasks, Request
from fastapi.responses import FileResponse

from ..config import UPLOAD_DIR, RESULTS_DIR, MAX_FILE_SIZE_BYTES, ALLOWED_EXTENSIONS
from ..models.schemas import ConvertUrlRequest, TaskResponse, TaskStatusResponse
from ..db.database import get_task_status
from ..services.convert_service import convert_service
from ..services.rate_limiter import check_rate_limit, record_conversion, get_ip_limits

router = APIRouter()


def _get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


# ───────────────────────────────────────────────────────────────────
# V-01 fix: SSRF 防护
# /url 端点只允许 http/https，禁止 file://、data:、内网/回环/链路本地/元数据端点。
# 核心库 convert_uri 作为通用工具保留 file:// 等能力（CLI/MCP 合法用途），
# 安全校验在信任边界（本端点）完成，符合 markitdown README 的"调用方负责输入校验"设计。
# 残留风险：DNS rebinding（解析时公网 IP，连接时内网 IP）与 HTTP 重定向跳转至内网，
# 需在核心库 requests session 层做 allow_redirects=False + 逐跳校验才能完全消除。
# ───────────────────────────────────────────────────────────────────
_BLOCKED_PORTS = {22, 23, 25, 110, 143, 993, 995, 3306, 5432, 6379, 9200, 9300, 27017, 11211}
_MAX_URL_LENGTH = 2048


def _is_blocked_ip(ip_obj: ipaddress._BaseAddress) -> bool:
    """拒绝内网/回环/链路本地/保留/未指定/组播地址。"""
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local      # 含 169.254.x（云元数据端点）
        or ip_obj.is_reserved
        or ip_obj.is_unspecified     # 0.0.0.0 / ::
        or ip_obj.is_multicast
    )


def _validate_url(url: str) -> str:
    """校验用户提交的 URL，防御 SSRF。返回原 URL，不合法则抛 HTTPException(400)。"""
    if not url or len(url) > _MAX_URL_LENGTH:
        raise HTTPException(status_code=400, detail="URL 无效或过长")

    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise HTTPException(status_code=400, detail="仅支持 http/https 协议")
    hostname = parsed.hostname
    if not hostname:
        raise HTTPException(status_code=400, detail="URL 缺少主机名")

    # 端口黑名单（常见管理/数据库/缓存端口）
    port = parsed.port
    if port and port in _BLOCKED_PORTS:
        raise HTTPException(status_code=400, detail="目标端口被禁止访问")

    # 解析目标 IP：先试字面量 IP，再试 DNS 解析
    try:
        ip_obj = ipaddress.ip_address(hostname)  # 字面量 IP（如 127.0.0.1）
    except ValueError:
        # 域名 → DNS 解析
        try:
            infos = socket.getaddrinfo(
                hostname,
                port or (443 if parsed.scheme == "https" else 80),
                type=socket.SOCK_STREAM,
            )
            resolved_ip = infos[0][4][0]
        except socket.gaierror:
            raise HTTPException(status_code=400, detail="域名解析失败")
        try:
            ip_obj = ipaddress.ip_address(resolved_ip)
        except ValueError:
            raise HTTPException(status_code=400, detail="无法解析目标 IP")

    if _is_blocked_ip(ip_obj):
        raise HTTPException(status_code=400, detail="禁止访问内网或保留地址")

    return url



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

    # V-01 fix: SSRF 防护 —— 校验 URL scheme/IP/端口，阻断 file://、内网、元数据端点
    safe_url = _validate_url(req.url)

    task_id = str(uuid.uuid4())

    background_tasks.add_task(
        convert_service.convert_url,
        url=safe_url,
        task_id=task_id,
        client_ip=ip,
    )

    return TaskResponse(
        task_id=task_id,
        status="processing",
        source_url=safe_url,
    )


@router.get("/limits")
async def get_limits(request: Request):
    ip = _get_client_ip(request)
    return get_ip_limits(ip)


@router.get("/{task_id}", response_model=TaskStatusResponse)
async def get_conversion_status(request: Request, task_id: str):
    ip = _get_client_ip(request)
    task = get_task_status(task_id, client_ip=ip)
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
        download_url=download_url,
    )


@router.get("/{task_id}/download")
async def download_result(request: Request, task_id: str):
    ip = _get_client_ip(request)
    task = get_task_status(task_id, client_ip=ip)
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
def get_content_slice(request: Request, task_id: str, offset: int = 0, limit: int = 200_000):
    """Return a bounded slice of a completed result for paginated reading.

    This is a `def` (sync) endpoint so FastAPI runs it in the threadpool,
    never blocking the event loop. The frontend pages through the result with
    successive `offset`/`limit` calls instead of downloading the whole document
    (which can be tens of MB for large EPUBs) into the browser at once.
    """
    ip = _get_client_ip(request)
    task = get_task_status(task_id, client_ip=ip)
    if not task or task["status"] != "completed":
        raise HTTPException(status_code=404, detail="结果不可用")

    result_file = RESULTS_DIR / f"{task_id}.md"
    if not result_file.exists():
        raise HTTPException(status_code=404, detail="结果文件不存在")

    if offset < 0 or limit < 1 or limit > 1_000_000:
        raise HTTPException(status_code=400, detail="无效的 offset/limit")

    text = result_file.read_text(encoding="utf-8")
    total = len(text)
    length = min(limit, max(0, total - offset))
    return {
        "content": text[offset : offset + length],
        "offset": offset,
        "length": length,
        "total": total,
    }

