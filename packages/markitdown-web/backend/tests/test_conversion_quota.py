import datetime as dt
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import convert
from app.api.auth import router as auth_router
from app.api.convert import router as convert_router
from app.api.dashboard import router as dashboard_router
from app.api.history import router as history_router
from app.db import database as db
from app.security import AuthMiddleware
from app.services import rate_limiter, submission_limiter, upload_validation

UTC = dt.UTC
NOW = dt.datetime(2026, 12, 24, 12, 0, 0, tzinfo=UTC)


@pytest.fixture
def quota_app(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "db" / "test.db")
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    monkeypatch.setattr(convert, "UPLOAD_DIR", uploads)
    monkeypatch.setattr(convert.convert_service, "convert_file", AsyncMock())
    monkeypatch.setattr(convert.convert_service, "convert_url", AsyncMock())
    db.init_db()
    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.include_router(auth_router, prefix="/api/v1/auth")
    app.include_router(convert_router, prefix="/api/v1/convert")
    app.include_router(dashboard_router, prefix="/api/v1/dashboard")
    app.include_router(history_router, prefix="/api/v1/history")
    return app


def _register(client: TestClient, email: str) -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "correct-horse-battery",
            "display_name": email.split("@")[0],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _auth_headers(payload: dict, tenant_id: str | None = None) -> dict:
    headers = {"Authorization": f"Bearer {payload['access_token']}"}
    if tenant_id:
        headers["X-Tenant-ID"] = tenant_id
    return headers


def _insert_conversion(
    task_id: str,
    tenant_id: str,
    *,
    status: str = "completed",
    created_at: dt.datetime = NOW,
    created_by: str = "user-1",
):
    conn = db.get_db()
    conn.execute(
        "INSERT INTO conversions "
        "(task_id, tenant_id, created_by, client_ip, status, filename, "
        "source_url, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            task_id,
            tenant_id,
            created_by,
            "10.0.0.1",
            status,
            "file.txt",
            None,
            created_at.isoformat(),
        ),
    )
    conn.commit()
    conn.close()


def _count_rows(tenant_id: str | None = None) -> int:
    conn = db.get_db()
    try:
        if tenant_id is None:
            return conn.execute("SELECT COUNT(*) FROM conversions").fetchone()[0]
        return conn.execute(
            "SELECT COUNT(*) FROM conversions WHERE tenant_id=?", (tenant_id,)
        ).fetchone()[0]
    finally:
        conn.close()


def test_zero_usage_tenant_is_not_affected_by_saturated_tenant(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "db" / "test.db")
    db.init_db()
    now = NOW
    for index in range(30):
        _insert_conversion(
            f"busy-{index}",
            "tenant-busy",
            created_at=now - dt.timedelta(minutes=10),
        )

    limited, reason = rate_limiter.reserve_conversion(
        "tenant-busy", task_id="busy-next", created_by="user-a", now=now
    )
    assert limited is False
    assert "5 小时" in reason
    assert "2026-12-24T16:50:00Z" in reason  # oldest at 11:50 + 5h

    allowed, reason = rate_limiter.reserve_conversion(
        "tenant-new", task_id="new-1", created_by="user-b", now=now
    )
    assert allowed is True
    assert reason == ""
    limits = rate_limiter.get_tenant_limits("tenant-new", now=now)
    assert limits["used_today"] == 1
    assert limits["used_5h"] == 1
    assert rate_limiter.get_tenant_limits("tenant-busy", now=now)["used_5h"] == 30


def test_quota_counts_from_conversions_and_shares_file_and_url(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "db" / "test.db")
    db.init_db()
    allowed, _ = rate_limiter.reserve_conversion(
        "tenant-1",
        task_id="file-1",
        created_by="user-1",
        client_ip="203.0.113.1",
        filename="a.txt",
        detected_format=".txt",
        now=NOW,
    )
    assert allowed
    allowed, _ = rate_limiter.reserve_conversion(
        "tenant-1",
        task_id="url-1",
        created_by="user-2",
        client_ip="198.51.100.9",
        source_url="https://example.com/",
        now=NOW,
    )
    assert allowed
    limits = rate_limiter.get_tenant_limits("tenant-1", now=NOW)
    assert limits["used_today"] == 2
    assert limits["used_5h"] == 2
    # Different client IP for the same tenant still shares the same bucket.
    allowed, _ = rate_limiter.reserve_conversion(
        "tenant-1",
        task_id="file-2",
        created_by="user-1",
        client_ip="192.0.2.50",
        filename="b.txt",
        now=NOW,
    )
    assert allowed
    assert rate_limiter.get_tenant_limits("tenant-1", now=NOW)["used_5h"] == 3


def test_five_hour_limit_reset_time_is_reported(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "db" / "test.db")
    db.init_db()
    now = NOW
    _insert_conversion("oldest", "tenant-1", created_at=now - dt.timedelta(hours=4))
    for index in range(29):
        _insert_conversion(
            f"recent-{index}", "tenant-1", created_at=now - dt.timedelta(minutes=5)
        )
    allowed, reason = rate_limiter.reserve_conversion(
        "tenant-1", task_id="next", created_by="user-1", now=now
    )
    assert allowed is False
    assert reason == (
        "已超过当前账号 5 小时转换上限（30 个文件），"
        "请在 2026-12-24T13:00:00Z 后重试"
    )
    limits = rate_limiter.get_tenant_limits("tenant-1", now=now)
    assert limits["used_5h"] == 30
    assert limits["five_hour_limit"] == 30
    assert limits["five_hour_reset_at"] == "2026-12-24T13:00:00Z"
    assert limits["daily_limit"] == 90
    assert limits["daily_reset_at"] == "2026-12-25T00:00:00Z"


def test_daily_limit_reset_time_is_reported(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "db" / "test.db")
    db.init_db()
    now = dt.datetime(2026, 12, 24, 20, 0, 0, tzinfo=UTC)
    # 90 earlier today, all outside the rolling 5-hour window.
    for index in range(90):
        _insert_conversion(
            f"earlier-{index}", "tenant-1", created_at=now - dt.timedelta(hours=10)
        )
    allowed, reason = rate_limiter.reserve_conversion(
        "tenant-1", task_id="next", created_by="user-1", now=now
    )
    assert allowed is False
    assert reason == (
        "已超过当前账号每日转换上限（90 个文件），"
        "请在 2026-12-25T00:00:00Z 后重试"
    )
    limits = rate_limiter.get_tenant_limits("tenant-1", now=now)
    assert limits["used_today"] == 90
    assert limits["used_5h"] == 0
    assert limits["daily_reset_at"] == "2026-12-25T00:00:00Z"


def test_failed_and_stale_processing_tasks_do_not_consume_quota(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "db" / "test.db")
    db.init_db()
    now = NOW
    _insert_conversion("ok", "tenant-1", status="completed", created_at=now - dt.timedelta(minutes=30))
    _insert_conversion("failed", "tenant-1", status="failed", created_at=now - dt.timedelta(minutes=20))
    _insert_conversion(
        "stuck",
        "tenant-1",
        status="processing",
        created_at=now - dt.timedelta(hours=7),  # beyond STALE_TASK_HOURS (6h)
    )
    _insert_conversion(
        "active",
        "tenant-1",
        status="processing",
        created_at=now - dt.timedelta(minutes=2),
    )
    limits = rate_limiter.get_tenant_limits("tenant-1", now=now)
    assert limits["used_today"] == 2
    assert limits["used_5h"] == 2
    allowed, _ = rate_limiter.reserve_conversion(
        "tenant-1", task_id="next", created_by="user-1", now=now
    )
    assert allowed is True


def test_reservation_is_atomic_under_concurrent_submissions(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "db" / "test.db")
    db.init_db()
    with patch.object(rate_limiter, "DAILY_LIMIT", 3), patch.object(
        rate_limiter, "FIVE_HOUR_LIMIT", 100
    ):
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(
                pool.map(
                    lambda index: rate_limiter.reserve_conversion(
                        "tenant-race",
                        task_id=f"race-{index}",
                        created_by="user-1",
                    ),
                    range(8),
                )
            )
    assert sum(1 for allowed, _ in results if allowed) == 3
    assert _count_rows("tenant-race") == 3


def test_invalid_url_and_invalid_file_do_not_consume_quota(quota_app):
    client = TestClient(quota_app)
    payload = _register(client, "alice@example.com")
    headers = _auth_headers(payload)

    bad_url = client.post(
        "/api/v1/convert/url", json={"url": "notaurl"}, headers=headers
    )
    assert bad_url.status_code == 400

    with patch.object(
        convert,
        "validate_upload_content",
        side_effect=upload_validation.UploadValidationError("内容无效"),
    ):
        bad_file = client.post(
            "/api/v1/convert/file",
            files={"file": ("bad.txt", b"not valid", "text/plain")},
            headers=headers,
        )
    assert bad_file.status_code == 400
    assert _count_rows(payload["active_tenant"]["id"]) == 0
    limits = client.get("/api/v1/convert/limits", headers=headers)
    assert limits.status_code == 200
    assert limits.json()["used_today"] == 0
    assert limits.json()["used_5h"] == 0


def test_limits_requires_auth_and_returns_tenant_fields(quota_app):
    anonymous = TestClient(quota_app)
    assert anonymous.get("/api/v1/convert/limits").status_code == 401

    client = TestClient(quota_app)
    payload = _register(client, "alice@example.com")
    response = client.get(
        "/api/v1/convert/limits", headers=_auth_headers(payload)
    )
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "used_today",
        "daily_limit",
        "used_5h",
        "five_hour_limit",
        "batch_limit",
        "daily_reset_at",
        "five_hour_reset_at",
    }
    assert body["used_today"] == 0
    assert body["used_5h"] == 0
    assert body["daily_limit"] == 90
    assert body["five_hour_limit"] == 30
    assert body["batch_limit"] == 3
    assert body["daily_reset_at"].endswith("Z")
    assert body["five_hour_reset_at"].endswith("Z")


def test_url_endpoint_returns_429_with_reset_time_for_full_tenant(quota_app):
    client = TestClient(quota_app)
    payload = _register(client, "alice@example.com")
    tenant_id = payload["active_tenant"]["id"]
    headers = _auth_headers(payload)
    now = dt.datetime.now(UTC)
    for index in range(30):
        _insert_conversion(
            f"full-{index}",
            tenant_id,
            created_at=now - dt.timedelta(minutes=2),
        )
    response = client.post(
        "/api/v1/convert/url",
        json={"url": "https://example.com/"},
        headers=headers,
    )
    assert response.status_code == 429
    detail = response.json()["detail"]
    assert detail.startswith("已超过当前账号 5 小时转换上限（30 个文件），请在 ")
    assert detail.endswith("Z 后重试")
    assert _count_rows(tenant_id) == 30

    other = TestClient(quota_app)
    other_payload = _register(other, "bob@example.com")
    other_limit = other.get(
        "/api/v1/convert/limits", headers=_auth_headers(other_payload)
    ).json()
    assert other_limit["used_5h"] == 0


def test_file_and_url_endpoints_share_tenant_quota_and_dashboard_history(quota_app):
    client = TestClient(quota_app)
    payload = _register(client, "alice@example.com")
    tenant_id = payload["active_tenant"]["id"]
    headers = _auth_headers(payload)
    with patch.object(convert, "validate_upload_content", return_value=None):
        upload = client.post(
            "/api/v1/convert/file",
            files={"file": ("note.txt", b"hello", "text/plain")},
            headers=headers,
        )
    assert upload.status_code == 202, upload.text
    url = client.post(
        "/api/v1/convert/url",
        json={"url": "https://example.com/"},
        headers=headers,
    )
    assert url.status_code == 202, url.text

    limits = client.get("/api/v1/convert/limits", headers=headers).json()
    assert limits["used_today"] == 2
    assert limits["used_5h"] == 2
    dashboard = client.get("/api/v1/dashboard", headers=headers).json()
    assert dashboard["total_conversions"] == 2
    assert dashboard["today_conversions"] == 2
    history = client.get("/api/v1/history", headers=headers).json()
    assert history["total"] == 2


def test_same_tenant_members_share_quota_and_tenant_header_selects_bucket(quota_app):
    first = TestClient(quota_app)
    first_payload = _register(first, "alice@example.com")
    tenant_a = first_payload["active_tenant"]["id"]
    user_a = first_payload["user"]["id"]

    second = TestClient(quota_app)
    second_payload = _register(second, "bob@example.com")
    user_b = second_payload["user"]["id"]
    tenant_b = second_payload["active_tenant"]["id"]

    conn = db.get_db()
    conn.execute(
        "INSERT INTO memberships (tenant_id, user_id, role, status, created_at) "
        "VALUES (?, ?, 'member', 'active', ?)",
        (tenant_a, user_b, dt.datetime.now(UTC).isoformat()),
    )
    conn.commit()
    conn.close()

    # Bob acting in tenant A (via X-Tenant-ID) shares Alice's bucket.
    assert (
        first.post(
            "/api/v1/convert/url",
            json={"url": "https://example.com/"},
            headers=_auth_headers(first_payload),
        ).status_code
        == 202
    )
    tenant_a_limits = second.get(
        "/api/v1/convert/limits",
        headers=_auth_headers(second_payload, tenant_id=tenant_a),
    ).json()
    assert tenant_a_limits["used_today"] == 1

    # Bob's own active tenant B is unaffected.
    tenant_b_limits = second.get(
        "/api/v1/convert/limits",
        headers=_auth_headers(second_payload, tenant_id=tenant_b),
    ).json()
    assert tenant_b_limits["used_today"] == 0
    assert tenant_b_limits["used_5h"] == 0
    assert user_a != user_b


def test_quota_429_includes_retry_after_for_five_hour_and_daily(quota_app):
    client = TestClient(quota_app)
    payload = _register(client, "alice@example.com")
    tenant_id = payload["active_tenant"]["id"]
    headers = _auth_headers(payload)
    for index in range(30):
        _insert_conversion(
            f"retry-5h-{index}",
            tenant_id,
            created_at=NOW - dt.timedelta(minutes=2),
        )
    with patch.object(rate_limiter, "_now", return_value=NOW):
        response = client.post(
            "/api/v1/convert/url",
            json={"url": "https://example.com/"},
            headers=headers,
        )
    assert response.status_code == 429
    # Oldest row 11:58 + 5h = 16:58; NOW is 12:00 -> 4h58m = 17880s.
    assert response.headers["Retry-After"] == "17880"
    assert "2026-12-24T16:58:00Z" in response.json()["detail"]

    daily_client = TestClient(quota_app)
    daily_payload = _register(daily_client, "bob@example.com")
    daily_tenant = daily_payload["active_tenant"]["id"]
    daily_headers = _auth_headers(daily_payload)
    daily_now = dt.datetime(2026, 12, 24, 20, 0, 0, tzinfo=UTC)
    for index in range(90):
        _insert_conversion(
            f"retry-daily-{index}",
            daily_tenant,
            created_at=daily_now - dt.timedelta(hours=10),
        )
    with patch.object(rate_limiter, "_now", return_value=daily_now):
        daily = daily_client.post(
            "/api/v1/convert/url",
            json={"url": "https://example.com/"},
            headers=daily_headers,
        )
    assert daily.status_code == 429
    assert daily.headers["Retry-After"] == "14400"
    assert "2026-12-25T00:00:00Z" in daily.json()["detail"]


def test_submission_limit_counts_invalid_attempts_and_isolates_tenants(quota_app):
    client = TestClient(quota_app)
    alice = _register(client, "alice@example.com")
    alice_headers = _auth_headers(alice)
    other = TestClient(quota_app)
    bob = _register(other, "bob@example.com")
    bob_headers = _auth_headers(bob)
    with patch.object(submission_limiter, "CONVERT_SUBMIT_PER_MINUTE", 2), patch.object(
        submission_limiter, "CONVERT_SUBMIT_PER_HOUR", 100
    ):
        invalid_url = client.post(
            "/api/v1/convert/url", json={"url": "notaurl"}, headers=alice_headers
        )
        assert invalid_url.status_code == 400
        invalid_file = client.post(
            "/api/v1/convert/file",
            files={"file": ("bad.exe", b"nope", "application/octet-stream")},
            headers=alice_headers,
        )
        assert invalid_file.status_code == 400

        blocked = client.post(
            "/api/v1/convert/url",
            json={"url": "https://example.com/"},
            headers=alice_headers,
        )
        assert blocked.status_code == 429
        assert blocked.json()["detail"] == "提交过于频繁，请稍后再试"
        retry_after = int(blocked.headers["Retry-After"])
        assert 1 <= retry_after <= 60
        # Rejected attempts do not reserve conversion quota.
        limits = client.get("/api/v1/convert/limits", headers=alice_headers).json()
        assert limits["used_5h"] == 0

        # Another tenant has an independent submission bucket.
        bob_ok = other.post(
            "/api/v1/convert/url",
            json={"url": "https://example.com/"},
            headers=bob_headers,
        )
        assert bob_ok.status_code == 202


def test_submission_limit_counts_successful_attempts_without_false_positives(quota_app):
    client = TestClient(quota_app)
    payload = _register(client, "alice@example.com")
    headers = _auth_headers(payload)
    with patch.object(submission_limiter, "CONVERT_SUBMIT_PER_MINUTE", 2), patch.object(
        submission_limiter, "CONVERT_SUBMIT_PER_HOUR", 100
    ):
        for _ in range(2):
            accepted = client.post(
                "/api/v1/convert/url",
                json={"url": "https://example.com/"},
                headers=headers,
            )
            assert accepted.status_code == 202, accepted.text
        blocked = client.post(
            "/api/v1/convert/url",
            json={"url": "https://example.com/"},
            headers=headers,
        )
        assert blocked.status_code == 429
        assert int(blocked.headers["Retry-After"]) >= 1
        limits = client.get("/api/v1/convert/limits", headers=headers).json()
        assert limits["used_5h"] == 2


def test_submission_limiter_minute_and_hour_windows_and_bounded_lru():
    with patch.object(submission_limiter, "CONVERT_SUBMIT_PER_MINUTE", 2), patch.object(
        submission_limiter, "CONVERT_SUBMIT_PER_HOUR", 100
    ):
        submission_limiter.consume_submission("tenant-1", now=100.0)
        submission_limiter.consume_submission("tenant-1", now=101.0)
        with pytest.raises(submission_limiter.SubmissionRateLimited) as exc:
            submission_limiter.consume_submission("tenant-1", now=102.0)
        assert exc.value.retry_after == 58
        # Once the oldest minute entry expires, the tenant is admitted again.
        submission_limiter.consume_submission("tenant-1", now=160.0)

    submission_limiter.reset_submission_limits()
    with patch.object(submission_limiter, "CONVERT_SUBMIT_PER_MINUTE", 1000), patch.object(
        submission_limiter, "CONVERT_SUBMIT_PER_HOUR", 2
    ):
        submission_limiter.consume_submission("tenant-2", now=200.0)
        submission_limiter.consume_submission("tenant-2", now=201.0)
        with pytest.raises(submission_limiter.SubmissionRateLimited) as exc:
            submission_limiter.consume_submission("tenant-2", now=202.0)
        assert exc.value.retry_after == 3598
        submission_limiter.consume_submission("tenant-2", now=3800.0)

    submission_limiter.reset_submission_limits()
    with patch.object(submission_limiter, "CONVERT_SUBMIT_MAX_TRACKED_TENANTS", 2):
        submission_limiter.consume_submission("tenant-a", now=1.0)
        submission_limiter.consume_submission("tenant-b", now=2.0)
        submission_limiter.consume_submission("tenant-c", now=3.0)
        assert len(submission_limiter._attempts) == 2


def test_file_cleanup_on_reserve_exception_and_quota_rejection(quota_app):
    from app.services.rate_limiter import QuotaReservation

    client = TestClient(quota_app, raise_server_exceptions=False)
    payload = _register(client, "alice@example.com")
    headers = _auth_headers(payload)
    with patch.object(convert, "validate_upload_content", return_value=None):
        with patch.object(
            convert, "reserve_conversion", side_effect=RuntimeError("db locked")
        ):
            failed = client.post(
                "/api/v1/convert/file",
                files={"file": ("note.txt", b"hello", "text/plain")},
                headers=headers,
            )
        assert failed.status_code == 500
        assert list(convert.UPLOAD_DIR.iterdir()) == []

        with patch.object(
            convert,
            "reserve_conversion",
            return_value=QuotaReservation(False, "已超过当前账号 5 小时转换上限", 42),
        ):
            limited = client.post(
                "/api/v1/convert/file",
                files={"file": ("note.txt", b"hello", "text/plain")},
                headers=headers,
            )
        assert limited.status_code == 429
        assert limited.headers["Retry-After"] == "42"
        assert list(convert.UPLOAD_DIR.iterdir()) == []


def test_status_db_call_is_offloaded_from_event_loop():
    import asyncio
    import threading
    import time

    from fastapi import HTTPException
    from starlette.requests import Request

    from app.security import AuthContext

    principal = AuthContext(
        session_id="session",
        user_id="user-1",
        email="user@example.com",
        display_name="User",
        tenant_id="tenant-1",
        tenant_name="Workspace",
        role="owner",
    )
    request = Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/v1/convert/missing",
            "raw_path": b"/api/v1/convert/missing",
            "query_string": b"",
            "headers": [],
            "client": ("127.0.0.1", 1234),
            "server": ("testserver", 80),
            "scheme": "http",
            "state": {"auth": principal},
        }
    )
    main_thread = threading.get_ident()
    worker_threads = []

    def slow_lookup(*args, **kwargs):
        worker_threads.append(threading.get_ident())
        time.sleep(0.15)
        return None

    async def scenario():
        ticks = 0

        async def ticker():
            nonlocal ticks
            for _ in range(5):
                await asyncio.sleep(0.02)
                ticks += 1

        tick_task = asyncio.create_task(ticker())
        with patch.object(convert, "get_task_status", side_effect=slow_lookup):
            with pytest.raises(HTTPException) as exc:
                await convert.get_conversion_status(
                    request, "missing", principal=principal
                )
        await tick_task
        return exc.value.status_code, ticks

    status_code, ticks = asyncio.run(scenario())
    assert status_code == 404
    assert ticks == 5  # event loop kept scheduling while SQLite was busy
    assert worker_threads and worker_threads[0] != main_thread


def _package_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _frontend_batch_cap() -> int:
    frontend = _package_root() / "frontend/src/components/FileDropZone.tsx"
    source = frontend.read_text(encoding="utf-8")
    match = re.search(r"MAX_BATCH_FILES\s*=\s*(\d+)", source)
    assert match, "MAX_BATCH_FILES constant not found in FileDropZone.tsx"
    return int(match.group(1))


def _submission_limit_defaults() -> dict[str, dict[str, int]]:
    """Parse every shipped source of truth for the submission defaults."""
    package = _package_root()
    root = package.parents[1]
    config_source = (package / "backend/app/config.py").read_text(encoding="utf-8")
    env_source = (package / ".env.example").read_text(encoding="utf-8")

    def config_default(name: str) -> int:
        match = re.search(
            rf'{name}\s*=\s*_positive_int_env\(\s*"{name}"\s*,\s*(\d+)\s*\)',
            config_source,
        )
        assert match, f"config.py default for {name} not found"
        return int(match.group(1))

    def env_default(name: str) -> int:
        match = re.search(rf"^{name}=(\d+)\s*$", env_source, re.MULTILINE)
        assert match, f".env.example default for {name} not found"
        return int(match.group(1))

    defaults: dict[str, dict[str, int]] = {}
    for name in ("CONVERT_SUBMIT_PER_MINUTE", "CONVERT_SUBMIT_PER_HOUR"):
        compose_values = []
        for compose_path in (
            root / "docker-compose.yml",
            package / "docker-compose.yml",
        ):
            compose_source = compose_path.read_text(encoding="utf-8")
            match = re.search(rf"\$\{{{name}:-(\d+)\}}", compose_source)
            assert match, f"{compose_path.name} interpolation for {name} not found"
            compose_values.append(int(match.group(1)))
        defaults[name] = {
            "config.py": config_default(name),
            ".env.example": env_default(name),
            "root docker-compose.yml": compose_values[0],
            "package docker-compose.yml": compose_values[1],
        }

    readme_source = (package / "README-Docker.md").read_text(encoding="utf-8")
    match = re.search(
        r"\|\s*`CONVERT_SUBMIT_PER_MINUTE`\s*/\s*`CONVERT_SUBMIT_PER_HOUR`\s*"
        r"\|\s*`(\d+)`\s*/\s*`(\d+)`\s*\|",
        readme_source,
    )
    assert match, "README-Docker submission-limit table row not found"
    defaults["CONVERT_SUBMIT_PER_MINUTE"]["README-Docker.md"] = int(match.group(1))
    defaults["CONVERT_SUBMIT_PER_HOUR"]["README-Docker.md"] = int(match.group(2))
    return defaults


def test_full_frontend_batch_of_20_files_is_not_submission_limited(
    quota_app, monkeypatch
):
    """A full frontend batch uploaded serially must never hit the limiter."""
    batch_cap = _frontend_batch_cap()
    # Isolate behavior from process environment; the shipped-default guard is
    # covered by the file-parsing tests below.
    monkeypatch.setattr(submission_limiter, "CONVERT_SUBMIT_PER_MINUTE", 30)
    monkeypatch.setattr(submission_limiter, "CONVERT_SUBMIT_PER_HOUR", 120)
    client = TestClient(quota_app)
    payload = _register(client, "alice@example.com")
    headers = _auth_headers(payload)
    with patch.object(convert, "validate_upload_content", return_value=None):
        for index in range(batch_cap):
            response = client.post(
                "/api/v1/convert/file",
                files={"file": (f"note-{index}.txt", b"hello", "text/plain")},
                headers=headers,
            )
            assert response.status_code == 202, response.text
    limits = client.get("/api/v1/convert/limits", headers=headers).json()
    assert limits["used_5h"] == batch_cap


def test_submission_limit_defaults_are_consistent_across_config_and_docs():
    defaults = _submission_limit_defaults()
    for name, sources in defaults.items():
        assert len(set(sources.values())) == 1, (name, sources)


def test_submission_limit_defaults_cover_the_frontend_batch_cap():
    defaults = _submission_limit_defaults()
    batch_cap = _frontend_batch_cap()
    assert defaults["CONVERT_SUBMIT_PER_MINUTE"]["config.py"] >= batch_cap
    assert defaults["CONVERT_SUBMIT_PER_HOUR"]["config.py"] >= batch_cap
