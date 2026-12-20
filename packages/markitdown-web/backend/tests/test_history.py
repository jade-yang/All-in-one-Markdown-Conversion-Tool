import asyncio
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from starlette.requests import Request

from app.api import convert, history
from app.security import AuthContext


PRINCIPAL = AuthContext(
    session_id="session",
    user_id="user-1",
    email="user@example.com",
    display_name="User",
    tenant_id="tenant-1",
    tenant_name="Workspace",
    role="owner",
)


def _request() -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/v1/history",
            "raw_path": b"/api/v1/history",
            "query_string": b"page=1&limit=20",
            "headers": [(b"x-forwarded-for", b"127.0.0.1")],
            "client": ("127.0.0.1", 50000),
            "server": ("127.0.0.1", 8000),
            "scheme": "http",
            "state": {"auth": PRINCIPAL},
        }
    )


class HistoryTests(unittest.TestCase):
    def test_history_accepts_legacy_rows_with_missing_file_metadata(self):
        legacy_rows = [
            {
                "task_id": "legacy-url-task",
                "filename": None,
                "file_size": None,
                "detected_format": None,
                "markdown_length": 167,
                "status": "completed",
                "created_at": "2026-07-07T09:33:26+00:00",
                "completed_at": "2026-07-07T09:33:27+00:00",
            }
        ]

        with patch.object(history, "get_history", return_value=(legacy_rows, 1)):
            response = asyncio.run(
                history.list_history(
                    _request(), page=1, limit=20, format=None, principal=PRINCIPAL
                )
            )

        self.assertEqual(response.total, 1)
        self.assertIsNone(response.items[0].filename)
        self.assertIsNone(response.items[0].file_size)
        self.assertIsNone(response.items[0].detected_format)

    def test_status_response_is_compact_and_exposes_result_url(self):
        task = {
            "task_id": "large-task",
            "status": "completed",
            "filename": "report.pdf",
            "source_url": None,
            "file_size": 1024,
            "detected_format": ".pdf",
            "markdown_preview": "preview",
            "markdown_full": "x" * 10_000_000,
            "markdown_length": 10_000_000,
            "created_at": "2026-08-03T09:00:00+00:00",
            "completed_at": "2026-08-03T09:00:01+00:00",
            "error_message": None,
        }

        with TemporaryDirectory() as temp_dir:
            Path(temp_dir, "large-task.md").write_text("result", encoding="utf-8")
            with patch.object(
                convert, "get_task_status", return_value=task
            ), patch.object(convert, "RESULTS_DIR", Path(temp_dir)):
                response = asyncio.run(
                    convert.get_conversion_status(
                        _request(), "large-task", principal=PRINCIPAL
                    )
                )

        payload = response.model_dump(exclude_none=True)
        self.assertNotIn("markdown_full", payload)
        self.assertNotIn("markdown_preview", payload)
        self.assertEqual(payload["download_url"], "/api/v1/convert/large-task/download")

    def test_url_result_uses_fallback_download_filename(self):
        task = {
            "task_id": "url-task",
            "status": "completed",
            "filename": None,
        }

        with TemporaryDirectory() as temp_dir:
            Path(temp_dir, "url-task.md").write_text("result", encoding="utf-8")
            with patch.object(
                convert, "get_task_status", return_value=task
            ), patch.object(convert, "RESULTS_DIR", Path(temp_dir)):
                response = asyncio.run(
                    convert.download_result(_request(), "url-task", principal=PRINCIPAL)
                )

        self.assertIn("converted.md", response.headers["content-disposition"])

    def test_content_slice_returns_bounded_range(self):
        body = "0123456789" * 100  # 1000 chars
        task = {
            "task_id": "slice-task",
            "status": "completed",
            "filename": "book.epub",
        }

        with TemporaryDirectory() as temp_dir:
            Path(temp_dir, "slice-task.md").write_text(body, encoding="utf-8")
            with patch.object(
                convert, "get_task_status", return_value=task
            ), patch.object(convert, "RESULTS_DIR", Path(temp_dir)):
                res = convert.get_content_slice(
                    _request(), "slice-task", offset=10, limit=5, principal=PRINCIPAL
                )

        self.assertEqual(res["content"], "01234")
        self.assertEqual(res["offset"], 10)
        self.assertEqual(res["length"], 5)
        self.assertEqual(res["total"], 1000)

    def test_content_slice_rejects_invalid_offset_limit(self):
        task = {"task_id": "slice-task", "status": "completed"}
        with TemporaryDirectory() as temp_dir:
            Path(temp_dir, "slice-task.md").write_text("x", encoding="utf-8")
            with patch.object(
                convert, "get_task_status", return_value=task
            ), patch.object(convert, "RESULTS_DIR", Path(temp_dir)):
                with self.assertRaises(Exception):
                    convert.get_content_slice(
                        _request(),
                        "slice-task",
                        offset=-1,
                        limit=5,
                        principal=PRINCIPAL,
                    )


if __name__ == "__main__":
    unittest.main()
