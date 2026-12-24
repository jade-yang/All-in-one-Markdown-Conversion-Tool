"""
Core conversion service — safe downloads and orchestration for the sandbox worker.
"""

import asyncio
import logging
import re
import time
from pathlib import Path

import httpx
from markitdown import FileConversionException

from ..config import (
    CONVERSION_WORKER_SECRET,
    CONVERSION_WORKER_TIMEOUT_SECONDS,
    CONVERSION_WORKER_URL,
    RESULT_PREVIEW_LIMIT,
    RESULTS_DIR,
    UPLOAD_DIR,
)
from ..db.database import save_task, update_task_result
from ..errors import ConversionError, ErrorInfo, describe_error
from ..ws.manager import ws_manager
from .safe_http import download_url

logger = logging.getLogger(__name__)


class ConversionTimeoutError(TimeoutError):
    """Raised when a conversion worker exceeds its hard wall-clock budget."""


class WorkerBusyError(ConversionError):
    """Raised when the sandbox worker rejects work at its concurrency boundary."""

    def __init__(self, message: str = "转换队列繁忙，请稍后重试"):
        super().__init__(message, code="WORKER_BUSY", stage="worker", retryable=True)


def _read_preview(path: Path, limit: int) -> str:
    with path.open("r", encoding="utf-8") as handle:
        return handle.read(limit)


def _download_suffix(resource) -> str:
    disposition = resource.headers.get("content-disposition", "")
    match = re.search(r"filename\*?=([^;]+)", disposition, re.IGNORECASE)
    filename = match.group(1).strip().strip('"') if match else ""
    if not filename:
        from urllib.parse import urlsplit

        filename = Path(urlsplit(resource.final_url).path).name
    suffix = Path(filename).suffix.lower()
    if re.fullmatch(r"\.[a-z0-9]{1,10}", suffix):
        return suffix
    mimetype = resource.headers.get("content-type", "").split(";", 1)[0].lower()
    return {
        "application/pdf": ".pdf",
        "application/epub+zip": ".epub",
        "application/zip": ".zip",
        "text/html": ".html",
        "text/plain": ".txt",
        "text/csv": ".csv",
        "application/json": ".json",
    }.get(mimetype, ".bin")


def _write_download(path: Path, content: bytes) -> None:
    path.write_bytes(content)


def _parse_content_type(headers) -> tuple[str | None, str | None]:
    """Extract normalized mimetype and charset from response headers."""
    content_type = (headers or {}).get("content-type", "") or ""
    parts = [part.strip() for part in content_type.split(";")]
    mimetype = parts[0].lower() or None
    charset = None
    for part in parts[1:]:
        key, _, value = part.partition("=")
        if key.strip().lower() == "charset":
            value = value.strip().strip("\"'")
            if value:
                charset = value
    return mimetype, charset


def _extract_title(preview: str) -> str | None:
    """Use the leading Markdown H1 as the page/document title when present."""
    for line in (preview or "").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("# "):
            title = stripped[2:].strip().lstrip("#").strip()
            return title[:300] or None
        return None
    return None


class ConversionWorkerClient:
    async def convert(
        self,
        task_id: str,
        file_path: Path,
        *,
        source_url: str | None = None,
        mimetype: str | None = None,
        charset: str | None = None,
    ) -> tuple[Path, int]:
        if len(CONVERSION_WORKER_SECRET) < 32:
            raise RuntimeError(
                "CONVERSION_WORKER_SECRET must be at least 32 characters"
            )
        output_path = RESULTS_DIR / f"{task_id}.md"
        request_payload = {
            "task_id": task_id,
            "input_path": str(file_path.resolve()),
            "output_path": str(output_path.resolve()),
        }
        if source_url:
            request_payload["source_url"] = source_url
        if mimetype:
            request_payload["mimetype"] = mimetype
        if charset:
            request_payload["charset"] = charset
        try:
            async with httpx.AsyncClient(
                timeout=CONVERSION_WORKER_TIMEOUT_SECONDS, trust_env=False
            ) as client:
                response = await client.post(
                    f"{CONVERSION_WORKER_URL}/internal/convert",
                    headers={"Authorization": f"Bearer {CONVERSION_WORKER_SECRET}"},
                    json=request_payload,
                )
        except httpx.TimeoutException as exc:
            raise ConversionTimeoutError("转换超时，请缩小文件后重试") from exc
        if response.status_code == 429:
            raise WorkerBusyError("转换队列繁忙，请稍后重试")
        if response.status_code == 422:
            detail = None
            try:
                detail = response.json().get("detail")
            except Exception:
                detail = None
            if isinstance(detail, dict):
                http_status = detail.get("http_status")
                try:
                    http_status = int(http_status) if http_status is not None else None
                except (TypeError, ValueError):
                    http_status = None
                raise ConversionError(
                    str(detail.get("error") or "转换失败，请稍后重试"),
                    code=str(detail.get("error_code") or "CONVERT_FAILED"),
                    stage=str(detail.get("error_stage") or "parse"),
                    http_status=http_status,
                    retryable=bool(detail.get("retryable")),
                )
            raise FileConversionException("文件转换失败，请检查文件是否损坏或格式是否受支持")
        if response.status_code != 200:
            raise RuntimeError("Conversion worker request failed")
        payload = response.json()
        if not output_path.is_file():
            raise FileConversionException("转换结果不可用")
        return output_path, int(payload["length"])


conversion_worker_client = ConversionWorkerClient()


class ConvertService:
    async def _run_worker(
        self,
        task_id: str,
        *,
        file_path: Path,
        stream_info: dict | None = None,
    ) -> tuple[str, int]:
        if stream_info:
            result_path, markdown_length = await conversion_worker_client.convert(
                task_id, file_path, **stream_info
            )
        else:
            result_path, markdown_length = await conversion_worker_client.convert(
                task_id, file_path
            )
        preview = await asyncio.to_thread(
            _read_preview, result_path, RESULT_PREVIEW_LIMIT
        )
        return preview, markdown_length

    async def convert_file(
        self,
        file_path: Path,
        original_filename: str,
        task_id: str,
        file_size: int,
        tenant_id: str,
        created_by: str,
        client_ip: str = "",
    ):
        started = time.monotonic()
        logger.info("Conversion started task_id=%s source=file", task_id)
        try:
            save_task(
                task_id=task_id,
                tenant_id=tenant_id,
                created_by=created_by,
                client_ip=client_ip,
                status="processing",
                filename=original_filename,
                file_size=file_size,
                detected_format=file_path.suffix.lower(),
            )
            await ws_manager.send(
                task_id,
                "started",
                {
                    "message": f"开始转换 {original_filename}",
                    "filename": original_filename,
                },
            )
            await ws_manager.send(
                task_id,
                "detecting",
                {
                    "message": f"检测文件类型: {file_path.suffix.lower()}",
                },
            )
            await ws_manager.send(
                task_id,
                "converting",
                {
                    "message": "正在提取文本内容...",
                },
            )
            preview, markdown_length = await self._run_worker(
                task_id, file_path=file_path
            )
            duration_ms = int((time.monotonic() - started) * 1000)
            await asyncio.to_thread(
                update_task_result,
                task_id,
                "completed",
                preview,
                markdown_length,
                None,
                duration_ms=duration_ms,
                page_title=_extract_title(preview),
            )
            logger.info(
                "Conversion completed task_id=%s source=file duration_ms=%s length=%s",
                task_id,
                duration_ms,
                markdown_length,
            )
            await _notify(
                task_id,
                "completed",
                {
                    "task_id": task_id,
                    "length": markdown_length,
                    "message": "转换完成",
                },
            )
        except Exception as exc:
            duration_ms = int((time.monotonic() - started) * 1000)
            info = describe_error(exc)
            logger.error(
                "Conversion failed task_id=%s source=file filename=%s error_code=%s "
                "error_stage=%s http_status=%s duration_ms=%s error_type=%s",
                task_id,
                original_filename,
                info.code,
                info.stage,
                info.http_status,
                duration_ms,
                type(exc).__name__,
                exc_info=True,
            )
            await _persist_failure(task_id, info, duration_ms=duration_ms)
            await _notify(
                task_id,
                "failed",
                {
                    "error": info.message,
                    "error_code": info.code,
                    "error_stage": info.stage,
                    "retryable": info.retryable,
                    "message": "转换失败",
                },
            )

    async def convert_url(
        self,
        url: str,
        task_id: str,
        tenant_id: str,
        created_by: str,
        client_ip: str = "",
    ):
        started = time.monotonic()
        logger.info("Conversion started task_id=%s source=url", task_id)
        download_path: Path | None = None
        try:
            save_task(
                task_id=task_id,
                tenant_id=tenant_id,
                created_by=created_by,
                client_ip=client_ip,
                status="processing",
                source_url=url,
            )
            await ws_manager.send(
                task_id,
                "started",
                {
                    "message": f"开始获取 {url[:60]}...",
                },
            )
            await ws_manager.send(
                task_id,
                "converting",
                {
                    "message": "正在下载并转换...",
                },
            )
            resource = await asyncio.to_thread(download_url, url)
            download_path = UPLOAD_DIR / f"{task_id}.url{_download_suffix(resource)}"
            await asyncio.to_thread(_write_download, download_path, resource.content)
            final_url = getattr(resource, "final_url", None) or url
            mimetype, charset = _parse_content_type(getattr(resource, "headers", None))
            preview, markdown_length = await self._run_worker(
                task_id,
                file_path=download_path,
                stream_info={
                    "source_url": final_url,
                    "mimetype": mimetype,
                    "charset": charset,
                },
            )
            duration_ms = int((time.monotonic() - started) * 1000)
            await asyncio.to_thread(
                update_task_result,
                task_id,
                "completed",
                preview,
                markdown_length,
                None,
                duration_ms=duration_ms,
                page_title=_extract_title(preview),
            )
            logger.info(
                "Conversion completed task_id=%s source=url url=%s duration_ms=%s "
                "length=%s",
                task_id,
                url,
                duration_ms,
                markdown_length,
            )
            await _notify(
                task_id,
                "completed",
                {
                    "task_id": task_id,
                    "length": markdown_length,
                    "message": "转换完成",
                },
            )
        except Exception as exc:
            duration_ms = int((time.monotonic() - started) * 1000)
            info = describe_error(exc)
            logger.error(
                "Conversion failed task_id=%s source=url url=%s error_code=%s "
                "error_stage=%s http_status=%s duration_ms=%s error_type=%s",
                task_id,
                url,
                info.code,
                info.stage,
                info.http_status,
                duration_ms,
                type(exc).__name__,
                exc_info=True,
            )
            await _persist_failure(task_id, info, duration_ms=duration_ms)
            await _notify(
                task_id,
                "failed",
                {
                    "error": info.message,
                    "error_code": info.code,
                    "error_stage": info.stage,
                    "retryable": info.retryable,
                    "message": "转换失败",
                },
            )
        finally:
            if download_path is not None:
                download_path.unlink(missing_ok=True)


async def _persist_failure(
    task_id: str, info: ErrorInfo, *, duration_ms: int | None = None
) -> None:
    await asyncio.to_thread(
        update_task_result,
        task_id,
        "failed",
        "",
        0,
        info.message,
        error_code=info.code,
        error_stage=info.stage,
        http_status=info.http_status,
        duration_ms=duration_ms,
    )


async def _notify(task_id: str, event: str, data: dict) -> None:
    """Best-effort WS notification; persistence must not depend on clients."""
    try:
        await ws_manager.send(task_id, event, data)
    except Exception:
        logger.warning(
            "WebSocket notification failed task_id=%s event=%s",
            task_id,
            event,
            exc_info=True,
        )


convert_service = ConvertService()
