"""
Core conversion service — wraps markitdown SDK
"""

import uuid
import asyncio
from pathlib import Path
from markitdown import MarkItDown
from markitdown import FileConversionException, UnsupportedFormatException

from ..config import UPLOAD_DIR, RESULTS_DIR, RESULT_PREVIEW_LIMIT
from ..db.database import save_task, update_task_result
from ..ws.manager import ws_manager


def _write_text(path: Path, text: str) -> None:
    """Plain function so it can be passed to run_in_executor."""
    path.write_text(text, encoding="utf-8")


class ConvertService:
    def __init__(self):
        self.md = MarkItDown()

    async def convert_file(
        self,
        file_path: Path,
        original_filename: str,
        task_id: str,
        file_size: int,
        client_ip: str = "",
    ):
        detected_format = file_path.suffix.lower()
        save_task(
            task_id=task_id,
            client_ip=client_ip,
            status="processing",
            filename=original_filename,
            file_size=file_size,
            detected_format=detected_format,
        )

        await ws_manager.send(task_id, "started", {
            "message": f"开始转换 {original_filename}",
            "filename": original_filename,
        })
        await ws_manager.send(task_id, "detecting", {
            "message": f"检测文件类型: {detected_format}",
        })
        await ws_manager.send(task_id, "converting", {
            "message": "正在提取文本内容...",
        })

        try:
            loop = asyncio.get_running_loop()

            # Conversion is CPU-bound; keep it off the event loop.
            result = await loop.run_in_executor(
                None,
                lambda: self.md.convert_local(str(file_path)),
            )

            markdown_text = result.text_content
            markdown_length = len(markdown_text)
            preview = markdown_text[:RESULT_PREVIEW_LIMIT]

            # Save result to file — blocking disk I/O, off the event loop so a
            # huge result (e.g. from a large EPUB) cannot stall every request.
            result_path = RESULTS_DIR / f"{task_id}.md"
            await loop.run_in_executor(None, _write_text, result_path, markdown_text)

            # Persist only a bounded preview in the database. This is a fast,
            # small write; run it off the loop anyway for safety.
            await loop.run_in_executor(
                None,
                update_task_result,
                task_id,
                "completed",
                preview,
                markdown_length,
                None,
            )

            await ws_manager.send(task_id, "completed", {
                "task_id": task_id,
                "length": markdown_length,
                "message": "转换完成",
            })

        except (FileConversionException, UnsupportedFormatException) as e:
            await _persist_failure(task_id, e)
            await ws_manager.send(task_id, "failed", {
                "error": str(e),
                "message": f"转换失败: {e}",
            })

        except Exception as e:
            await _persist_failure(task_id, e)
            await ws_manager.send(task_id, "failed", {
                "error": str(e),
                "message": f"未知错误: {e}",
            })

    async def convert_url(self, url: str, task_id: str, client_ip: str = ""):
        save_task(
            task_id=task_id,
            client_ip=client_ip,
            status="processing",
            source_url=url,
        )

        await ws_manager.send(task_id, "started", {
            "message": f"开始获取 {url[:60]}...",
        })
        await ws_manager.send(task_id, "converting", {
            "message": "正在下载并转换...",
        })

        try:
            loop = asyncio.get_running_loop()

            # Conversion is CPU/network-bound; keep it off the event loop.
            result = await loop.run_in_executor(
                None,
                lambda: self.md.convert_uri(url),
            )

            markdown_text = result.text_content
            markdown_length = len(markdown_text)
            preview = markdown_text[:RESULT_PREVIEW_LIMIT]

            result_path = RESULTS_DIR / f"{task_id}.md"
            await loop.run_in_executor(None, _write_text, result_path, markdown_text)

            await loop.run_in_executor(
                None,
                update_task_result,
                task_id,
                "completed",
                preview,
                markdown_length,
                None,
            )

            await ws_manager.send(task_id, "completed", {
                "task_id": task_id,
                "length": markdown_length,
                "message": "转换完成",
            })

        except Exception as e:
            await _persist_failure(task_id, e)
            await ws_manager.send(task_id, "failed", {
                "error": str(e),
                "message": f"转换失败: {e}",
            })


async def _persist_failure(task_id: str, e: Exception) -> None:
    """Record a failed task without blocking the event loop."""
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(
        None,
        update_task_result,
        task_id,
        "failed",
        "",
        0,
        str(e),
    )


convert_service = ConvertService()

