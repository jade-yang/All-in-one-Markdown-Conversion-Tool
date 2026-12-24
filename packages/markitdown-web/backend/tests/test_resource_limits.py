import asyncio
import io
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from starlette.background import BackgroundTasks
from starlette.requests import Request

from app.api import convert
from app.db import database as db
from app.models.schemas import ConvertUrlRequest
from app.services import convert_service, maintenance, rate_limiter
from app.security import AuthContext
from app.ws import manager as ws_manager_module
from app.ws.manager import WSManager


PRINCIPAL = AuthContext(
    session_id="session",
    user_id="user-1",
    email="user@example.com",
    display_name="User",
    tenant_id="tenant-1",
    tenant_name="Workspace",
    role="owner",
)


def _request():
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "raw_path": b"/",
            "query_string": b"",
            "headers": [],
            "client": ("203.0.113.10", 12345),
            "server": ("testserver", 80),
            "scheme": "http",
            "state": {"auth": PRINCIPAL},
        }
    )


def test_upload_stream_rejects_oversized_input_without_buffering_it_all(tmp_path):
    destination = tmp_path / "upload.bin"
    with pytest.raises(convert.UploadTooLargeError):
        convert._save_upload_stream(io.BytesIO(b"123456"), destination, 5, 2)
    assert destination.stat().st_size <= 5


def test_url_submission_reserves_tenant_quota_after_validation():
    tasks = BackgroundTasks()
    with patch.object(
        convert, "reserve_conversion", return_value=(True, "")
    ) as reserve, patch.object(
        convert, "_validate_url", return_value="https://example.com/"
    ):
        response = asyncio.run(
            convert.convert_url_endpoint(
                _request(),
                ConvertUrlRequest(url="https://example.com/"),
                tasks,
                PRINCIPAL,
            )
        )
    reserve.assert_called_once()
    assert reserve.call_args.args[0] == "tenant-1"
    assert reserve.call_args.kwargs["created_by"] == "user-1"
    assert reserve.call_args.kwargs["source_url"] == "https://example.com/"
    assert "203.0.113.10" not in reserve.call_args.args
    assert response.status == "processing"
    assert len(tasks.tasks) == 1


def test_content_slice_uses_utf8_byte_offsets(tmp_path):
    result = tmp_path / "task.md"
    result.write_text("甲😀乙", encoding="utf-8")
    task = {"task_id": "task", "status": "completed", "markdown_length": 3}
    with patch.object(convert, "get_task_status", return_value=task), patch.object(
        convert, "RESULTS_DIR", tmp_path
    ):
        first = convert.get_content_slice(
            _request(), "task", offset=0, limit=2, principal=PRINCIPAL
        )
        second = convert.get_content_slice(
            _request(),
            "task",
            offset=first["next_offset"],
            limit=2,
            principal=PRINCIPAL,
        )
    assert first["content"] == "甲😀"
    assert first["next_offset"] == len("甲😀".encode("utf-8"))
    assert second["content"] == "乙"
    assert second["next_offset"] == result.stat().st_size


def test_content_slice_never_reads_large_result_just_to_count_characters(tmp_path):
    result = tmp_path / "task.md"
    result.write_bytes(b"x" * (1024 * 1024))
    task = {"task_id": "task", "status": "completed", "markdown_length": 1024 * 1024}
    with patch.object(convert, "get_task_status", return_value=task), patch.object(
        convert, "RESULTS_DIR", tmp_path
    ), patch.object(Path, "read_text", side_effect=AssertionError("whole-file read")):
        payload = convert.get_content_slice(
            _request(), "task", offset=0, limit=10, principal=PRINCIPAL
        )
    assert payload["content"] == "xxxxxxxxxx"
    assert payload["total"] == 1024 * 1024


def test_ttl_cleanup_removes_expired_metadata_and_files(tmp_path):
    uploads = tmp_path / "uploads"
    results = tmp_path / "results"
    uploads.mkdir()
    results.mkdir()
    db_path = tmp_path / "db" / "test.db"
    with patch.object(db, "DATABASE_PATH", db_path), patch.object(
        maintenance, "UPLOAD_DIR", uploads
    ), patch.object(maintenance, "RESULTS_DIR", results), patch.object(
        maintenance, "RESULT_TTL_HOURS", 1
    ):
        db.init_db()
        db.save_task("old", "tenant-1", "user-1", "ip", "completed", filename="old.txt")
        db.save_task("new", "tenant-1", "user-1", "ip", "completed", filename="new.txt")
        conn = db.get_db()
        conn.execute(
            "UPDATE conversions SET completed_at=? WHERE task_id='old'",
            ("2000-01-01T00:00:00+00:00",),
        )
        conn.commit()
        conn.close()
        (uploads / "old.txt").write_text("old", encoding="utf-8")
        (results / "old.md").write_text("old", encoding="utf-8")
        (uploads / "new.txt").write_text("new", encoding="utf-8")
        (results / "new.md").write_text("new", encoding="utf-8")

        assert maintenance.cleanup_expired_data() == 1

    assert not (uploads / "old.txt").exists()
    assert not (results / "old.md").exists()
    assert (uploads / "new.txt").exists()
    assert (results / "new.md").exists()


def test_websocket_rejects_untrusted_origin_before_connect():
    from app.main import websocket_endpoint

    ws = AsyncMock()
    ws.headers = {"origin": "https://evil.example"}
    ws.scope = {"state": {"owner_id": "owner-1"}}
    with patch("app.main.ws_manager.connect", new_callable=AsyncMock) as connect:
        asyncio.run(websocket_endpoint(ws, "task-1"))
    ws.close.assert_awaited_once_with(code=1008)
    connect.assert_not_awaited()


def test_websocket_manager_enforces_connection_caps():
    manager = WSManager()
    first = AsyncMock()
    second = AsyncMock()
    with patch.object(
        ws_manager_module, "WS_MAX_CONNECTIONS_PER_OWNER", 1
    ), patch.object(ws_manager_module, "WS_MAX_CONNECTIONS_PER_IP", 10):
        assert asyncio.run(
            manager.connect("task", first, owner_id="owner", client_ip="ip")
        )
        assert not asyncio.run(
            manager.connect("task", second, owner_id="owner", client_ip="ip")
        )
    manager.disconnect("task", first)


def test_conversion_worker_timeout_is_mapped(tmp_path):
    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, *args, **kwargs):
            raise httpx.ReadTimeout("worker timeout")

    with patch.object(convert_service, "RESULTS_DIR", tmp_path), patch.object(
        convert_service, "CONVERSION_WORKER_SECRET", "s" * 32
    ), patch.object(convert_service.httpx, "AsyncClient", return_value=FakeClient()):
        with pytest.raises(convert_service.ConversionTimeoutError):
            asyncio.run(
                convert_service.conversion_worker_client.convert(
                    "task", tmp_path / "task.txt"
                )
            )


def test_rate_limit_reservation_is_atomic_under_concurrency(tmp_path):
    db_path = tmp_path / "db" / "test.db"
    with patch.object(db, "DATABASE_PATH", db_path), patch.object(
        rate_limiter, "DAILY_LIMIT", 1
    ), patch.object(rate_limiter, "FIVE_HOUR_LIMIT", 100):
        db.init_db()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(
                pool.map(
                    lambda index: rate_limiter.reserve_conversion(
                        "tenant-1",
                        task_id=f"task-{index}",
                        created_by="user-1",
                    ),
                    range(2),
                )
            )
    assert sum(allowed for allowed, _ in results) == 1
