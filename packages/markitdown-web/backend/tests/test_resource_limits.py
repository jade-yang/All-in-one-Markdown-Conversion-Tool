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


def test_url_submission_consumes_the_same_atomic_quota_as_files():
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
    reserve.assert_called_once_with(
        "203.0.113.10", "convert/url", subject="user:user-1"
    )
    assert response.status == "processing"
    assert len(tasks.tasks) == 1


def test_invalid_url_does_not_consume_conversion_quota():
    from app.services import safe_http

    tasks = BackgroundTasks()
    with patch.object(convert, "reserve_conversion") as reserve, patch.object(
        safe_http,
        "validate_url_syntax",
        side_effect=safe_http.SafeUrlError("blocked"),
    ):
        with pytest.raises(Exception) as exc_info:
            asyncio.run(
                convert.convert_url_endpoint(
                    _request(),
                    ConvertUrlRequest(url="http://127.0.0.1/"),
                    tasks,
                    PRINCIPAL,
                )
            )
    assert getattr(exc_info.value, "status_code", None) == 400
    reserve.assert_not_called()
    assert tasks.tasks == []


def test_invalid_file_does_not_consume_conversion_quota(tmp_path):
    from fastapi import UploadFile

    tasks = BackgroundTasks()
    upload = UploadFile(filename="invalid.pdf", file=io.BytesIO(b"not a pdf"))
    with patch.object(convert, "UPLOAD_DIR", tmp_path), patch.object(
        convert, "reserve_conversion"
    ) as reserve, patch.object(
        convert,
        "validate_upload_content",
        side_effect=convert.UploadValidationError("invalid content"),
    ):
        with pytest.raises(Exception) as exc_info:
            asyncio.run(
                convert.convert_file_endpoint(_request(), upload, tasks, PRINCIPAL)
            )
    assert getattr(exc_info.value, "status_code", None) == 400
    reserve.assert_not_called()
    assert tasks.tasks == []
    assert list(tmp_path.iterdir()) == []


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
    ), patch.object(
        rate_limiter, "STORAGE_DIR", tmp_path
    ):
        db.init_db()
        rate_limiter.init_rate_db()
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


def test_websocket_connection_caps_prioritize_user_and_tenant_over_ip():
    manager = WSManager()
    first = AsyncMock()
    second = AsyncMock()
    third = AsyncMock()
    with patch.object(
        ws_manager_module, "WS_MAX_CONNECTIONS_PER_OWNER", 10
    ), patch.object(ws_manager_module, "WS_MAX_CONNECTIONS_PER_USER", 1), patch.object(
        ws_manager_module, "WS_MAX_CONNECTIONS_PER_IP", 10
    ):
        assert asyncio.run(
            manager.connect(
                "task",
                first,
                owner_id="tenant",
                user_id="user-a",
                client_ip="198.51.100.1",
            )
        )
        # Same user on another IP is still capped by the per-user limit.
        assert not asyncio.run(
            manager.connect(
                "task",
                second,
                owner_id="tenant",
                user_id="user-a",
                client_ip="198.51.100.2",
            )
        )
        # A different user sharing the tenant/NAT IP is allowed.
        assert asyncio.run(
            manager.connect(
                "task",
                third,
                owner_id="tenant",
                user_id="user-b",
                client_ip="198.51.100.1",
            )
        )
    manager.disconnect("task", first)
    manager.disconnect("task", third)

    with patch.object(
        ws_manager_module, "WS_MAX_CONNECTIONS_PER_OWNER", 10
    ), patch.object(ws_manager_module, "WS_MAX_CONNECTIONS_PER_USER", 10), patch.object(
        ws_manager_module, "WS_MAX_CONNECTIONS_PER_IP", 1
    ):
        assert asyncio.run(
            manager.connect(
                "task",
                first,
                owner_id="tenant",
                user_id="user-a",
                client_ip="203.0.113.9",
            )
        )
        assert not asyncio.run(
            manager.connect(
                "task",
                second,
                owner_id="tenant",
                user_id="user-b",
                client_ip="203.0.113.9",
            )
        )
        manager.disconnect("task", first)
        assert asyncio.run(
            manager.connect(
                "task",
                second,
                owner_id="tenant",
                user_id="user-b",
                client_ip="203.0.113.9",
            )
        )
        manager.disconnect("task", second)


def test_websocket_manager_releases_quota_when_accept_is_cancelled():
    manager = WSManager()
    cancelled = AsyncMock()
    cancelled.accept.side_effect = asyncio.CancelledError
    replacement = AsyncMock()
    with patch.object(
        ws_manager_module, "WS_MAX_CONNECTIONS_PER_OWNER", 1
    ), patch.object(ws_manager_module, "WS_MAX_CONNECTIONS_PER_USER", 1), patch.object(
        ws_manager_module, "WS_MAX_CONNECTIONS_PER_IP", 1
    ):
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(
                manager.connect(
                    "task",
                    cancelled,
                    owner_id="owner",
                    user_id="user",
                    client_ip="198.51.100.7",
                )
            )
        assert manager._owner_counts == {}
        assert manager._user_counts == {}
        assert manager._ip_counts == {}
        assert manager._owners == {}
        assert manager._users == {}
        assert manager._ips == {}
        assert manager.connections == {}
        assert asyncio.run(
            manager.connect(
                "task",
                replacement,
                owner_id="owner",
                user_id="user",
                client_ip="198.51.100.7",
            )
        )
        manager.disconnect("task", replacement)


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
    with patch.object(rate_limiter, "STORAGE_DIR", tmp_path), patch.object(
        rate_limiter, "DAILY_LIMIT", 1
    ), patch.object(rate_limiter, "FIVE_HOUR_LIMIT", 100):
        rate_limiter.init_rate_db()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(
                pool.map(lambda _: rate_limiter.reserve_conversion("ip"), range(2))
            )
    assert sum(allowed for allowed, _ in results) == 1


def test_per_user_quota_isolates_accounts_sharing_an_ip(tmp_path):
    with patch.object(rate_limiter, "STORAGE_DIR", tmp_path), patch.object(
        rate_limiter, "SUBJECT_DAILY_LIMIT", 1
    ), patch.object(rate_limiter, "SUBJECT_FIVE_HOUR_LIMIT", 100):
        rate_limiter.init_rate_db()
        assert rate_limiter.reserve_conversion(
            "203.0.113.10", "convert/file", subject="user:a"
        )[0]
        allowed, reason = rate_limiter.reserve_conversion(
            "203.0.113.10", "convert/file", subject="user:a"
        )
        assert not allowed
        assert "账号" in reason
        assert rate_limiter.reserve_conversion(
            "203.0.113.10", "convert/file", subject="user:b"
        )[0]


def test_rate_db_migrates_legacy_table_without_subject_column(tmp_path):
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    import sqlite3

    legacy = sqlite3.connect(str(db_dir / "rate_limit.db"))
    legacy.execute(
        "CREATE TABLE rate_log (id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "ip TEXT NOT NULL, endpoint TEXT NOT NULL, created_at TEXT NOT NULL)"
    )
    legacy.commit()
    legacy.close()
    with patch.object(rate_limiter, "STORAGE_DIR", tmp_path):
        rate_limiter.init_rate_db()
        assert rate_limiter.reserve_conversion(
            "203.0.113.10", "convert/file", subject="user:a"
        )[0]
        limits = rate_limiter.get_ip_limits("203.0.113.10", subject="user:a")
    assert limits["used_today"] == 1
    assert limits["subject_used_today"] == 1
