import datetime as dt
from concurrent.futures import ThreadPoolExecutor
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
from app.services import rate_limiter, upload_validation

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
