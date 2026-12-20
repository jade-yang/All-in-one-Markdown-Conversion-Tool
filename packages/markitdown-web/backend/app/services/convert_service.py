"""
Core conversion service — safe downloads and orchestration for the sandbox worker.
"""

import asyncio
import logging
import re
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
from ..errors import public_error_message
from ..ws.manager import ws_manager
from .safe_http import download_url

logger = logging.getLogger(__name__)


class ConversionTimeoutError(TimeoutError):
    """Raised when a conversion worker exceeds its hard wall-clock budget."""


class WorkerBusyError(RuntimeError):
    """Raised when the sandbox worker rejects work at its concurrency boundary."""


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


class ConversionWorkerClient:
    async def convert(self, task_id: str, file_path: Path) -> tuple[Path, int]:
        if len(CONVERSION_WORKER_SECRET) < 32:
            raise RuntimeError(
                "CONVERSION_WORKER_SECRET must be at least 32 characters"
            )
        output_path = RESULTS_DIR / f"{task_id}.md"
        try:
            async with httpx.AsyncClient(
                timeout=CONVERSION_WORKER_TIMEOUT_SECONDS, trust_env=False
            ) as client:
                response = await client.post(
                    f"{CONVERSION_WORKER_URL}/internal/convert",
                    headers={"Authorization": f"Bearer {CONVERSION_WORKER_SECRET}"},
                    json={
                        "task_id": task_id,
                        "input_path": str(file_path.resolve()),
                        "output_path": str(output_path.resolve()),
                    },
                )
        except httpx.TimeoutException as exc:
            raise ConversionTimeoutError("转换超时，请缩小文件后重试") from exc
        if response.status_code == 429:
            raise WorkerBusyError("转换队列繁忙，请稍后重试")
        if response.status_code == 422:
            raise FileConversionException("文件转换失败，请检查文件是否损坏或格式是否受支持")
        if response.status_code != 200:
            raise RuntimeError("Conversion worker request failed")
        payload = response.json()
        if not output_path.is_file():
            raise FileConversionException("转换结果不可用")
        return output_path, int(payload["length"])


conversion_worker_client = ConversionWorkerClient()


class ConvertService:
    async def _run_worker(self, task_id: str, *, file_path: Path) -> tuple[str, int]:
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
        logger.info("Conversion started task_id=%s source=file", task_id)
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

        try:
            preview, markdown_length = await self._run_worker(
                task_id, file_path=file_path
            )
            await asyncio.to_thread(
                update_task_result,
                task_id,
                "completed",
                preview,
                markdown_length,
                None,
            )
            await ws_manager.send(
                task_id,
                "completed",
                {
                    "task_id": task_id,
                    "length": markdown_length,
                    "message": "转换完成",
                },
            )
        except Exception as exc:
            message = public_error_message(exc)
            logger.warning(
                "Conversion failed task_id=%s error_type=%s",
                task_id,
                type(exc).__name__,
            )
            await _persist_failure(task_id, message)
            await ws_manager.send(
                task_id,
                "failed",
                {
                    "error": message,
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
        save_task(
            task_id=task_id,
            tenant_id=tenant_id,
            created_by=created_by,
            client_ip=client_ip,
            status="processing",
            source_url=url,
        )
        logger.info("Conversion started task_id=%s source=url", task_id)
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

        download_path: Path | None = None
        try:
            resource = await asyncio.to_thread(download_url, url)
            download_path = UPLOAD_DIR / f"{task_id}.url{_download_suffix(resource)}"
            await asyncio.to_thread(_write_download, download_path, resource.content)
            preview, markdown_length = await self._run_worker(
                task_id, file_path=download_path
            )
            await asyncio.to_thread(
                update_task_result,
                task_id,
                "completed",
                preview,
                markdown_length,
                None,
            )
            await ws_manager.send(
                task_id,
                "completed",
                {
                    "task_id": task_id,
                    "length": markdown_length,
                    "message": "转换完成",
                },
            )
        except Exception as exc:
            message = public_error_message(exc)
            logger.warning(
                "Conversion failed task_id=%s error_type=%s",
                task_id,
                type(exc).__name__,
            )
            await _persist_failure(task_id, message)
            await ws_manager.send(
                task_id,
                "failed",
                {
                    "error": message,
                    "message": "转换失败",
                },
            )
        finally:
            if download_path is not None:
                download_path.unlink(missing_ok=True)


async def _persist_failure(task_id: str, message: str) -> None:
    await asyncio.to_thread(
        update_task_result,
        task_id,
        "failed",
        "",
        0,
        message,
    )


convert_service = ConvertService()
