"""Soft-delete regression tests (RES-MD-20261224-01).

Deleting conversion history must hide rows from all user-visible reads without
removing the row from the quota ledger; TTL cleanup still physically removes
expired rows.
"""

import datetime as dt
import sqlite3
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
from app.services import maintenance, rate_limiter

UTC = dt.UTC
NOW = dt.datetime(2026, 12, 24, 12, 0, 0, tzinfo=UTC)


@pytest.fixture
def soft_delete_app(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "db" / "test.db")
    uploads = tmp_path / "uploads"
    results = tmp_path / "results"
    uploads.mkdir()
    results.mkdir()
    monkeypatch.setattr(convert, "UPLOAD_DIR", uploads)
    monkeypatch.setattr(convert, "RESULTS_DIR", results)
    monkeypatch.setattr(maintenance, "UPLOAD_DIR", uploads)
    monkeypatch.setattr(maintenance, "RESULTS_DIR", results)
    monkeypatch.setattr(convert.convert_service, "convert_file", AsyncMock())
    monkeypatch.setattr(convert.convert_service, "convert_url", AsyncMock())
    db.init_db()
    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.include_router(auth_router, prefix="/api/v1/auth")
    app.include_router(convert_router, prefix="/api/v1/convert")
    app.include_router(dashboard_router, prefix="/api/v1/dashboard")
    app.include_router(history_router, prefix="/api/v1/history")
    return app, results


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


def _auth_headers(payload: dict) -> dict:
    return {"Authorization": f"Bearer {payload['access_token']}"}


def _insert_completed(
    task_id: str,
    tenant_id: str,
    *,
    created_at: dt.datetime = NOW,
    filename: str = "file.txt",
    detected_format: str = ".txt",
    markdown_length: int = 12,
):
    conn = db.get_db()
    conn.execute(
        "INSERT INTO conversions "
        "(task_id, tenant_id, created_by, client_ip, status, filename, "
        "detected_format, markdown_length, created_at, completed_at) "
        "VALUES (?, ?, ?, ?, 'completed', ?, ?, ?, ?, ?)",
        (
            task_id,
            tenant_id,
            "user-1",
            "10.0.0.1",
            filename,
            detected_format,
            markdown_length,
            created_at.isoformat(),
            (created_at + dt.timedelta(seconds=1)).isoformat(),
        ),
    )
    conn.commit()
    conn.close()


def _row(task_id: str):
    conn = db.get_db()
    try:
        row = conn.execute(
            "SELECT * FROM conversions WHERE task_id=?", (task_id,)
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def _submit_file_task(client: TestClient, headers: dict) -> str:
    with patch.object(convert, "validate_upload_content", return_value=None):
        response = client.post(
            "/api/v1/convert/file",
            files={"file": ("note.txt", b"hello", "text/plain")},
            headers=headers,
        )
    assert response.status_code == 202, response.text
    return response.json()["task_id"]


def _limits(client: TestClient, headers: dict) -> dict:
    response = client.get("/api/v1/convert/limits", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_deleting_history_does_not_reset_quota_and_still_returns_429(soft_delete_app):
    app, _ = soft_delete_app
    client = TestClient(app)
    payload = _register(client, "alice@example.com")
    tenant_id = payload["active_tenant"]["id"]
    headers = _auth_headers(payload)
    for index in range(30):
        _insert_completed(
            f"quota-task-{index}",
            tenant_id,
            created_at=NOW - dt.timedelta(minutes=2),
        )

    for index in range(30):
        response = client.delete(f"/api/v1/history/quota-task-{index}", headers=headers)
        assert response.status_code == 200, response.text
        assert response.json() == {"ok": True}

    # Rows are retained (soft deleted) and still count toward the quota.
    assert _row("quota-task-0")["deleted_at"] is not None
    limits = client.get("/api/v1/convert/limits", headers=headers).json()
    assert limits["used_today"] == 30
    assert limits["used_5h"] == 30
    history = client.get("/api/v1/history", headers=headers).json()
    assert history["total"] == 0
    assert history["items"] == []
    dashboard = client.get("/api/v1/dashboard", headers=headers).json()
    assert dashboard["total_conversions"] == 0
    assert dashboard["today_conversions"] == 0
    assert dashboard["recent"] == []
    assert sum(item["cnt"] for item in dashboard["hourly"]) == 0

    with patch.object(rate_limiter, "_now", return_value=NOW):
        blocked = client.post(
            "/api/v1/convert/url",
            json={"url": "https://example.com/"},
            headers=headers,
        )
    assert blocked.status_code == 429
    assert blocked.json()["detail"] == (
        "已超过当前账号 5 小时转换上限（30 个文件），" "请在 2026-12-24T16:58:00Z 后重试"
    )


def test_deleting_processing_task_keeps_it_counted_until_failed(soft_delete_app):
    app, _ = soft_delete_app
    client = TestClient(app)
    payload = _register(client, "alice@example.com")
    headers = _auth_headers(payload)
    with patch.object(rate_limiter, "FIVE_HOUR_LIMIT", 1), patch.object(
        rate_limiter, "DAILY_LIMIT", 100
    ), patch.object(rate_limiter, "_now", return_value=NOW):
        first = client.post(
            "/api/v1/convert/url",
            json={"url": "https://example.com/"},
            headers=headers,
        )
        assert first.status_code == 202
        task_id = first.json()["task_id"]
        deleted = client.delete(f"/api/v1/history/{task_id}", headers=headers)
        assert deleted.status_code == 200
        assert _row(task_id)["deleted_at"] is not None

        # Soft-deleting a processing row does not free its quota slot.
        limits = client.get("/api/v1/convert/limits", headers=headers).json()
        assert limits["used_5h"] == 1
        blocked = client.post(
            "/api/v1/convert/url",
            json={"url": "https://example.com/"},
            headers=headers,
        )
        assert blocked.status_code == 429

        # Only once the task actually fails does it stop occupying quota.
        conn = db.get_db()
        conn.execute(
            "UPDATE conversions SET status='failed' WHERE task_id=?", (task_id,)
        )
        conn.commit()
        conn.close()
        assert (
            client.get("/api/v1/convert/limits", headers=headers).json()["used_5h"] == 0
        )
        retry = client.post(
            "/api/v1/convert/url",
            json={"url": "https://example.com/"},
            headers=headers,
        )
        assert retry.status_code == 202


def test_deleting_processing_file_task_keeps_source_and_quota(soft_delete_app):
    app, _ = soft_delete_app
    client = TestClient(app)
    payload = _register(client, "processing-file@example.com")
    headers = _auth_headers(payload)
    with patch.object(rate_limiter, "_now", return_value=NOW):
        task_id = _submit_file_task(client, headers)
        source = convert.UPLOAD_DIR / f"{task_id}.txt"
        assert source.exists()
        before = _limits(client, headers)
        assert before["used_5h"] == 1
        assert before["used_today"] == 1

        deleted = client.delete(f"/api/v1/history/{task_id}", headers=headers)
        assert deleted.status_code == 200, deleted.text

        after = _limits(client, headers)
        assert after["used_5h"] == 1
        assert after["used_today"] == 1
        assert source.exists()
        assert _row(task_id)["deleted_at"] is not None
        history = client.get("/api/v1/history", headers=headers).json()
        assert history["total"] == 0
        assert history["items"] == []
        detail = client.get(f"/api/v1/convert/{task_id}", headers=headers)
        assert detail.status_code == 404


def test_completed_after_processing_delete_still_counts_in_quota(soft_delete_app):
    app, _ = soft_delete_app
    client = TestClient(app)
    payload = _register(client, "processing-complete@example.com")
    headers = _auth_headers(payload)
    with patch.object(rate_limiter, "_now", return_value=NOW):
        task_id = _submit_file_task(client, headers)
        source = convert.UPLOAD_DIR / f"{task_id}.txt"
        deleted = client.delete(f"/api/v1/history/{task_id}", headers=headers)
        assert deleted.status_code == 200, deleted.text
        assert source.exists()

        # The worker can now finish conversion on the retained source file.
        db.update_task_result(task_id, "completed", "# hi", 4)
        row = _row(task_id)
        assert row["status"] == "completed"
        assert row["deleted_at"] is not None
        after = _limits(client, headers)
        assert after["used_5h"] == 1
        assert after["used_today"] == 1
        assert client.get("/api/v1/history", headers=headers).json()["total"] == 0


def test_deleting_completed_task_removes_artifacts_without_quota_change(
    soft_delete_app,
):
    app, results = soft_delete_app
    client = TestClient(app)
    payload = _register(client, "completed-delete@example.com")
    headers = _auth_headers(payload)
    with patch.object(rate_limiter, "_now", return_value=NOW):
        task_id = _submit_file_task(client, headers)
        db.update_task_result(task_id, "completed", "# hi", 4)
        source = convert.UPLOAD_DIR / f"{task_id}.txt"
        result_file = results / f"{task_id}.md"
        result_file.write_text("# hi", encoding="utf-8")
        assert source.exists()
        assert result_file.exists()
        before = _limits(client, headers)
        assert before["used_5h"] == 1
        assert before["used_today"] == 1

        deleted = client.delete(f"/api/v1/history/{task_id}", headers=headers)
        assert deleted.status_code == 200, deleted.text

        after = _limits(client, headers)
        assert after["used_5h"] == 1
        assert after["used_today"] == 1
        assert not source.exists()
        assert not result_file.exists()
        assert _row(task_id)["deleted_at"] is not None


@pytest.mark.parametrize("status", ["processing", "completed", "failed"])
def test_delete_never_decreases_quota_for_any_status(soft_delete_app, status):
    app, _ = soft_delete_app
    client = TestClient(app)
    payload = _register(client, f"{status}-delete@example.com")
    tenant_id = payload["active_tenant"]["id"]
    headers = _auth_headers(payload)
    _insert_completed("quota-baseline", tenant_id, created_at=NOW)
    with patch.object(rate_limiter, "_now", return_value=NOW):
        task_id = _submit_file_task(client, headers)
        if status == "completed":
            db.update_task_result(task_id, "completed", "# hi", 4)
        elif status == "failed":
            db.update_task_result(task_id, "failed", "", 0, error_message="失败")
        source = convert.UPLOAD_DIR / f"{task_id}.txt"
        assert source.exists()

        before = _limits(client, headers)
        assert before["used_5h"] >= 1
        assert before["used_today"] >= 1
        deleted = client.delete(f"/api/v1/history/{task_id}", headers=headers)
        assert deleted.status_code == 200, deleted.text
        after = _limits(client, headers)
        assert after["used_5h"] == before["used_5h"]
        assert after["used_today"] == before["used_today"]

        assert source.exists() == (status == "processing")
        assert _row(task_id)["deleted_at"] is not None
        history = client.get("/api/v1/history", headers=headers).json()
        assert history["total"] == 1
        assert (
            client.get(f"/api/v1/convert/{task_id}", headers=headers).status_code == 404
        )


def test_soft_deleted_task_is_hidden_from_reads_and_get_download_404(soft_delete_app):
    app, results = soft_delete_app
    client = TestClient(app)
    payload = _register(client, "alice@example.com")
    tenant_id = payload["active_tenant"]["id"]
    headers = _auth_headers(payload)
    _insert_completed("soft-task", tenant_id, filename="doc.txt", markdown_length=4)
    result_file = results / "soft-task.md"
    result_file.write_text("# hi", encoding="utf-8")

    assert client.get("/api/v1/convert/soft-task", headers=headers).status_code == 200
    assert (
        client.get("/api/v1/convert/soft-task/download", headers=headers).status_code
        == 200
    )
    assert (
        client.get("/api/v1/convert/soft-task/content", headers=headers).status_code
        == 200
    )

    deleted = client.delete("/api/v1/history/soft-task", headers=headers)
    assert deleted.status_code == 200
    # Recreate the artifact to prove hiding is driven by deleted_at, not just
    # by the artifact cleanup that followed the history delete.
    result_file.write_text("# hi", encoding="utf-8")

    assert client.get("/api/v1/convert/soft-task", headers=headers).status_code == 404
    assert (
        client.get("/api/v1/convert/soft-task/download", headers=headers).status_code
        == 404
    )
    assert (
        client.get("/api/v1/convert/soft-task/content", headers=headers).status_code
        == 404
    )
    assert (
        client.delete("/api/v1/history/soft-task", headers=headers).status_code == 404
    )

    history = client.get("/api/v1/history", headers=headers).json()
    assert history["total"] == 0
    assert history["items"] == []
    filtered = client.get("/api/v1/history?format=.txt", headers=headers).json()
    assert filtered["total"] == 0
    dashboard = client.get("/api/v1/dashboard", headers=headers).json()
    assert dashboard["total_conversions"] == 0
    assert dashboard["completed_conversions"] == 0
    assert dashboard["today_conversions"] == 0
    assert dashboard["total_characters"] == 0
    assert dashboard["top_format"] is None
    assert dashboard["recent"] == []
    assert sum(item["cnt"] for item in dashboard["hourly"]) == 0

    limits = client.get("/api/v1/convert/limits", headers=headers).json()
    assert limits["used_today"] == 1
    assert limits["used_5h"] == 1
    row = _row("soft-task")
    assert row is not None
    assert row["deleted_at"] is not None


def test_soft_delete_keeps_tenant_isolation(soft_delete_app):
    app, _ = soft_delete_app
    alice_client = TestClient(app)
    alice = _register(alice_client, "alice@example.com")
    alice_headers = _auth_headers(alice)
    bob_client = TestClient(app)
    bob = _register(bob_client, "bob@example.com")
    bob_headers = _auth_headers(bob)
    alice_tenant = alice["active_tenant"]["id"]
    bob_tenant = bob["active_tenant"]["id"]
    _insert_completed("alice-task", alice_tenant)
    _insert_completed("bob-task", bob_tenant)

    assert (
        bob_client.delete("/api/v1/history/alice-task", headers=bob_headers).status_code
        == 404
    )
    assert (
        alice_client.delete(
            "/api/v1/history/alice-task", headers=alice_headers
        ).status_code
        == 200
    )
    assert (
        alice_client.get("/api/v1/history", headers=alice_headers).json()["total"] == 0
    )
    assert bob_client.get("/api/v1/history", headers=bob_headers).json()["total"] == 1
    assert (
        bob_client.get("/api/v1/convert/bob-task", headers=bob_headers).status_code
        == 200
    )
    assert (
        bob_client.get("/api/v1/convert/alice-task", headers=bob_headers).status_code
        == 404
    )
    alice_limits = alice_client.get(
        "/api/v1/convert/limits", headers=alice_headers
    ).json()
    bob_limits = bob_client.get("/api/v1/convert/limits", headers=bob_headers).json()
    assert alice_limits["used_5h"] == 1
    assert bob_limits["used_5h"] == 1
    assert _row("alice-task")["deleted_at"] is not None
    assert _row("bob-task")["deleted_at"] is None


def test_ttl_cleanup_physically_deletes_expired_soft_deleted_rows(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "db" / "test.db")
    db.init_db()
    db.save_task(
        "expired-soft", "tenant-1", "user-1", "ip", "completed", filename="a.txt"
    )
    assert db.delete_task("expired-soft", "tenant-1") is True
    conn = db.get_db()
    conn.execute(
        "UPDATE conversions SET created_at=?, completed_at=? WHERE task_id='expired-soft'",
        ("2000-01-01T00:00:00+00:00", "2000-01-01T00:00:01+00:00"),
    )
    conn.commit()
    conn.close()

    removed = db.delete_expired_tasks("2024-01-01T00:00:00+00:00")
    assert removed == ["expired-soft"]
    assert _row("expired-soft") is None


def test_save_task_upsert_does_not_reset_deleted_at(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "db" / "test.db")
    db.init_db()
    db.save_task(
        "upsert-soft", "tenant-1", "user-1", "ip", "completed", filename="a.txt"
    )
    assert db.delete_task("upsert-soft", "tenant-1") is True
    first_deleted_at = _row("upsert-soft")["deleted_at"]
    assert first_deleted_at is not None

    db.save_task("upsert-soft", "tenant-1", "user-1", "ip", "failed", filename="a.txt")
    row = _row("upsert-soft")
    assert row["deleted_at"] == first_deleted_at
    assert db.get_task_status("upsert-soft", "tenant-1") is None
    assert db.get_history("tenant-1")[1] == 0


def test_init_db_migrates_legacy_table_with_deleted_at_column(tmp_path, monkeypatch):
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE conversions (
            task_id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL DEFAULT '',
            tenant_id TEXT NOT NULL DEFAULT '',
            created_by TEXT,
            client_ip TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'processing',
            filename TEXT,
            source_url TEXT,
            file_size INTEGER,
            detected_format TEXT,
            markdown_preview TEXT,
            markdown_full TEXT,
            markdown_length INTEGER,
            error_message TEXT,
            created_at TEXT NOT NULL,
            completed_at TEXT
        )
        """
    )
    conn.execute(
        "INSERT INTO conversions (task_id, tenant_id, status, created_at) "
        "VALUES (?, ?, 'completed', ?)",
        ("legacy-visible", "tenant-1", "2026-12-24T11:00:00+00:00"),
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(db, "DATABASE_PATH", db_path)
    db.init_db()
    conn = db.get_db()
    columns = {row[1] for row in conn.execute("PRAGMA table_info(conversions)")}
    legacy_row = conn.execute(
        "SELECT deleted_at FROM conversions WHERE task_id='legacy-visible'"
    ).fetchone()
    conn.close()

    assert "deleted_at" in columns
    assert legacy_row["deleted_at"] is None
    assert (
        db.get_task_status("legacy-visible", "tenant-1")["task_id"] == "legacy-visible"
    )
    assert db.get_history("tenant-1")[1] == 1
