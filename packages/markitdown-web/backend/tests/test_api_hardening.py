import datetime as dt
import logging
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel
from starlette.requests import Request

from app.api.feedback import FeedbackRequest, submit_feedback
from app.config import _bounded_int_env, _origins_env, _ws_origins_default
from app.errors import install_error_handlers, public_error_message
from app.services import rate_limiter
from app.security import AuthContext
from markitdown import FileConversionException


def test_docs_are_disabled_by_default():
    from app.main import app

    assert app.docs_url is None
    assert app.redoc_url is None
    assert app.openapi_url is None


def test_unhandled_error_returns_generic_json():
    app = FastAPI()
    install_error_handlers(app)

    @app.get("/boom")
    async def boom():
        raise RuntimeError("secret internal detail")

    client = TestClient(app, raise_server_exceptions=False)
    response = client.get("/boom")

    assert response.status_code == 500
    assert response.json() == {"detail": "内部服务器错误"}
    assert "secret internal detail" not in response.text


def test_validation_errors_do_not_echo_input_values():
    app = FastAPI()
    install_error_handlers(app)

    class Payload(BaseModel):
        count: int

    @app.post("/validate")
    async def validate(payload: Payload):
        return payload

    client = TestClient(app)
    response = client.post("/validate", json={"count": "sensitive-value"})

    assert response.status_code == 422
    assert "sensitive-value" not in response.text
    assert response.json()["detail"][0]["loc"] == ["body", "count"]


def test_conversion_errors_are_safe_for_clients():
    exc = FileConversionException("private path C:/secret/file.pdf and parser detail")
    assert public_error_message(exc) == "文件转换失败，请检查文件是否损坏或格式是否受支持"
    assert "secret" not in public_error_message(exc)


def test_feedback_logs_metadata_without_user_content(caplog):
    caplog.set_level(logging.INFO)
    message = "sensitive feedback body"

    import asyncio

    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/feedback",
            "raw_path": b"/api/v1/feedback",
            "query_string": b"",
            "headers": [],
            "state": {
                "auth": AuthContext(
                    session_id="session",
                    user_id="user-1",
                    email="user@example.com",
                    display_name="User",
                    tenant_id="tenant-1",
                    tenant_name="Workspace",
                    role="member",
                )
            },
        }
    )
    asyncio.run(
        submit_feedback(
            FeedbackRequest(message=message, page="/private"),
            request,
            request.scope["state"]["auth"],
        )
    )

    assert message not in caplog.text
    assert "/private" not in caplog.text
    assert "message_length=" in caplog.text


def test_origin_allowlist_rejects_wildcards_and_paths(monkeypatch):
    monkeypatch.setenv("TEST_ORIGINS", "*")
    with pytest.raises(ValueError):
        _origins_env("TEST_ORIGINS")

    monkeypatch.setenv("TEST_ORIGINS", "https://example.com/path")
    with pytest.raises(ValueError):
        _origins_env("TEST_ORIGINS")

    monkeypatch.setenv("TEST_ORIGINS", "https://example.com, http://localhost:8080")
    assert _origins_env("TEST_ORIGINS") == (
        "https://example.com",
        "http://localhost:8080",
    )


def test_hash_concurrency_env_is_bounded(monkeypatch):
    monkeypatch.setenv("TEST_HASH_CONCURRENCY", "8")
    assert _bounded_int_env("TEST_HASH_CONCURRENCY", 2, 1, 8) == 8
    monkeypatch.setenv("TEST_HASH_CONCURRENCY", "9")
    with pytest.raises(ValueError, match="between 1 and 8"):
        _bounded_int_env("TEST_HASH_CONCURRENCY", 2, 1, 8)
    monkeypatch.setenv("TEST_HASH_CONCURRENCY", "0")
    with pytest.raises(ValueError, match="between 1 and 8"):
        _bounded_int_env("TEST_HASH_CONCURRENCY", 2, 1, 8)


def test_production_ws_origins_exclude_dev_origins():
    production = _ws_origins_default("production").split(",")
    assert production == ["https://markdown.906100.xyz"]
    assert not any(
        "localhost" in origin or "127.0.0.1" in origin for origin in production
    )

    development = _ws_origins_default("development").split(",")
    assert "https://markdown.906100.xyz" in development
    assert "http://localhost:8080" in development
    assert _ws_origins_default("test") == _ws_origins_default("development")

    root = Path(__file__).resolve().parents[4]
    for relative_path in (
        "docker-compose.yml",
        "packages/markitdown-web/docker-compose.yml",
    ):
        text = (root / relative_path).read_text(encoding="utf-8")
        ws_lines = [
            line.strip()
            for line in text.splitlines()
            if "WS_ALLOWED_ORIGINS=" in line and "${" in line
        ]
        assert ws_lines == [
            "- WS_ALLOWED_ORIGINS=${WS_ALLOWED_ORIGINS:-https://markdown.906100.xyz}"
        ], relative_path
        assert "localhost" not in ws_lines[0]
        assert "APP_ENV=${APP_ENV:-production}" in text

    env_example = (
        root / "packages/markitdown-web/.env.example"
    ).read_text(encoding="utf-8")
    assert "\nAPP_ENV=production\n" in env_example
    assert "\nWS_ALLOWED_ORIGINS=https://markdown.906100.xyz\n" in env_example

    deploy_script = (root / "deploy-markitdown.sh").read_text(encoding="utf-8")
    assert 'APP_ENV="${APP_ENV:-production}"' in deploy_script
    assert (
        'WS_ALLOWED_ORIGINS="${WS_ALLOWED_ORIGINS:-https://markdown.906100.xyz}"'
        in deploy_script
    )
    assert "WS_ALLOWED_ORIGINS=${WS_ALLOWED_ORIGINS}" in deploy_script


def test_deploy_script_restricts_env_permissions():
    root = Path(__file__).resolve().parents[4]
    script = (root / "deploy-markitdown.sh").read_text(encoding="utf-8")
    umask_index = script.index("umask 077")
    create_index = script.index("cat > .env")
    restore_index = script.index('umask "$ENV_UMASK"')
    chmod_index = script.rindex("chmod 600 .env")
    verify_index = script.index("stat -c '%a' .env")
    assert umask_index < create_index < restore_index < chmod_index < verify_index
    assert '"$ENV_PERM" != "600"' in script
    assert "exit 1" in script[verify_index : verify_index + 300]


def test_rate_log_cleanup_applies_retention_and_row_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(rate_limiter, "STORAGE_DIR", tmp_path)
    monkeypatch.setattr(rate_limiter, "RATE_LOG_RETENTION_DAYS", 7)
    monkeypatch.setattr(rate_limiter, "RATE_LOG_MAX_ROWS", 2)
    rate_limiter.init_rate_db()
    conn = rate_limiter.get_rate_db()
    now = dt.datetime.now(dt.UTC)
    conn.executemany(
        "INSERT INTO rate_log (ip, endpoint, created_at) VALUES (?, ?, ?)",
        [
            ("old", "convert/file", (now - dt.timedelta(days=30)).isoformat()),
            ("new-1", "convert/file", (now - dt.timedelta(minutes=3)).isoformat()),
            ("new-2", "convert/file", (now - dt.timedelta(minutes=2)).isoformat()),
            ("new-3", "convert/file", (now - dt.timedelta(minutes=1)).isoformat()),
        ],
    )
    conn.commit()
    conn.close()

    rate_limiter.cleanup_rate_logs()

    conn = rate_limiter.get_rate_db()
    rows = conn.execute("SELECT ip FROM rate_log ORDER BY id").fetchall()
    conn.close()
    assert [row["ip"] for row in rows] == ["new-2", "new-3"]


def test_container_base_images_are_digest_pinned():
    root = Path(__file__).resolve().parents[4]
    dockerfiles = [
        root / "Dockerfile",
        root / "packages/markitdown-web/backend/Dockerfile",
        root / "packages/markitdown-web/frontend/Dockerfile",
        root / "packages/markitdown-mcp/Dockerfile",
    ]
    for dockerfile in dockerfiles:
        from_lines = [
            line
            for line in dockerfile.read_text(encoding="utf-8").splitlines()
            if line.startswith("FROM ")
        ]
        assert from_lines
        assert all("@sha256:" in line for line in from_lines), dockerfile


def test_hsts_is_conditional_and_duplicated_for_static_assets():
    root = Path(__file__).resolve().parents[4]
    for relative_path in (
        "packages/markitdown-web/nginx/nginx.conf",
        "packages/markitdown-web/frontend/nginx.conf",
    ):
        content = (root / relative_path).read_text(encoding="utf-8")
        assert "map $forwarded_proto $hsts_header" in content
        assert 'https   "max-age=31536000; includeSubDomains";' in content
        assert (
            content.count("add_header Strict-Transport-Security $hsts_header always;")
            == 2
        )


def test_inner_nginx_passes_outer_client_ip_without_appending_gateway():
    root = Path(__file__).resolve().parents[4]
    for relative_path in (
        "packages/markitdown-web/nginx/nginx.conf",
        "packages/markitdown-web/frontend/nginx.conf",
    ):
        content = (root / relative_path).read_text(encoding="utf-8")
        assert "$proxy_add_x_forwarded_for" not in content, relative_path
        assert "proxy_set_header X-Forwarded-For $http_x_forwarded_for;" in content
        assert "proxy_set_header X-Real-IP $http_x_real_ip;" in content
        assert "proxy_set_header X-Forwarded-Proto $forwarded_proto;" in content


def test_nginx_websocket_location_forwards_real_client_ip():
    root = Path(__file__).resolve().parents[4]
    for relative_path in (
        "packages/markitdown-web/nginx/nginx.conf",
        "packages/markitdown-web/frontend/nginx.conf",
    ):
        content = (root / relative_path).read_text(encoding="utf-8")
        ws_block = content.split("location /api/v1/ws/ {", 1)[1].split("}", 1)[0]
        assert "proxy_set_header X-Real-IP $http_x_real_ip;" in ws_block
        assert "proxy_set_header X-Forwarded-For $http_x_forwarded_for;" in ws_block
        assert "proxy_set_header X-Forwarded-Proto $forwarded_proto;" in ws_block
        assert "X-Real-IP $remote_addr" not in ws_block
        assert "$proxy_add_x_forwarded_for" not in ws_block


def test_nginx_adds_auth_rate_limiting():
    root = Path(__file__).resolve().parents[4]
    for relative_path in (
        "packages/markitdown-web/nginx/nginx.conf",
        "packages/markitdown-web/frontend/nginx.conf",
    ):
        content = (root / relative_path).read_text(encoding="utf-8")
        assert "map $http_x_real_ip $client_ip_key" in content
        assert "default $http_x_real_ip;" in content
        assert "map $http_x_forwarded_for $client_ip_key" not in content
        assert "limit_req_zone $client_ip_key zone=auth_limit:10m" in content
        assert "location ~ ^/api/v1/auth/(login|register)/?$" in content
        assert "limit_req zone=auth_limit burst=10 nodelay;" in content
        assert "limit_req_status 429;" in content


def test_frontend_lockfile_uses_only_the_official_npm_registry():
    import json
    from urllib.parse import urlsplit

    root = Path(__file__).resolve().parents[4]
    frontend = root / "packages/markitdown-web/frontend"
    lock = json.loads((frontend / "package-lock.json").read_text(encoding="utf-8"))
    hosts = {
        urlsplit(package["resolved"]).netloc
        for package in lock.get("packages", {}).values()
        if package.get("resolved")
    }
    assert hosts == {"registry.npmjs.org"}
    assert "registry=https://registry.npmjs.org/" in (frontend / ".npmrc").read_text(
        encoding="utf-8"
    )
