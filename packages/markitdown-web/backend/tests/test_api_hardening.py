import logging
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel
from starlette.requests import Request

from app.api.feedback import FeedbackRequest, submit_feedback
from app.config import _origins_env
from app.errors import install_error_handlers, public_error_message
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


def test_hsts_is_only_added_by_the_outer_proxy_config():
    root = Path(__file__).resolve().parents[4]
    outer = (root / "packages/markitdown-web/nginx/nginx.conf").read_text(
        encoding="utf-8"
    )
    inner = (root / "packages/markitdown-web/frontend/nginx.conf").read_text(
        encoding="utf-8"
    )
    assert "map $forwarded_proto $hsts_header" in outer
    assert 'https   "max-age=31536000; includeSubDomains";' in outer
    assert outer.count("add_header Strict-Transport-Security $hsts_header always;") == 2
    # The inner frontend nginx must not add HSTS: host OpenResty (or the outer
    # template) already emits it, and two identical headers were observed.
    assert "add_header Strict-Transport-Security" not in inner
    assert "$hsts_header" not in inner


def test_proxy_configs_pass_through_client_ip_instead_of_appending_gateway():
    root = Path(__file__).resolve().parents[4]
    for relative_path in (
        "packages/markitdown-web/nginx/nginx.conf",
        "packages/markitdown-web/frontend/nginx.conf",
    ):
        content = (root / relative_path).read_text(encoding="utf-8")
        assert "$proxy_add_x_forwarded_for" not in content
        assert "map $http_x_real_ip $client_real_ip" in content
        assert "map $http_x_forwarded_for $client_forwarded_for" in content
        assert content.count("proxy_set_header X-Real-IP $client_real_ip;") == 3
        assert (
            content.count("proxy_set_header X-Forwarded-For $client_forwarded_for;")
            == 3
        )
        assert (
            content.count("proxy_set_header X-Forwarded-Proto $forwarded_proto;") == 3
        )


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


def test_compose_configs_publish_outer_port_on_loopback_only():
    root = Path(__file__).resolve().parents[4]
    compose_files = {
        "docker-compose.yml": "127.0.0.1:${PORT:-9090}:80",
        "packages/markitdown-web/docker-compose.yml": "127.0.0.1:${PORT:-8080}:80",
    }
    for relative_path, binding in compose_files.items():
        content = (root / relative_path).read_text(encoding="utf-8")
        assert binding in content
        assert "RATE_LOG_" not in content
        assert "CONVERT_SUBMIT_PER_MINUTE=${CONVERT_SUBMIT_PER_MINUTE:-30}" in content
        assert "CONVERT_SUBMIT_PER_HOUR" in content
    package_compose = (
        root / "packages/markitdown-web/docker-compose.yml"
    ).read_text(encoding="utf-8")
    assert "- \"8080:80\"" not in package_compose
    assert "- 8080:80" not in package_compose


def test_deprecated_rate_log_settings_are_removed_and_docs_are_synced():
    root = Path(__file__).resolve().parents[4]
    package = root / "packages/markitdown-web"
    for relative_path in (
        "backend/app/config.py",
        ".env.example",
        "README.md",
        "README-Docker.md",
    ):
        content = (package / relative_path).read_text(encoding="utf-8")
        assert "RATE_LOG_" not in content, relative_path

    docker_readme = (package / "README-Docker.md").read_text(encoding="utf-8")
    assert "$proxy_add_x_forwarded_for" not in docker_readme
    assert "内层 nginx" in docker_readme and "不可公网直连" in docker_readme
    assert "127.0.0.1:${PORT:-8080}" in docker_readme
    assert "CONVERT_SUBMIT_PER_MINUTE" in docker_readme
    assert "CONVERT_SUBMIT_PER_HOUR" in docker_readme
    assert "AUTH_HASH_MAX_CONCURRENCY" in docker_readme
    assert "TRUSTED_PROXIES" in docker_readme
    assert "real_ip_header CF-Connecting-IP" in docker_readme
    assert "set_real_ip_from" in docker_readme

    readme = (package / "README.md").read_text(encoding="utf-8")
    assert "127.0.0.1:${PORT:-8080}" in readme

    env_example = (package / ".env.example").read_text(encoding="utf-8")
    for key in (
        "CONVERT_SUBMIT_PER_MINUTE",
        "CONVERT_SUBMIT_PER_HOUR",
        "CONVERT_SUBMIT_MAX_TRACKED_TENANTS",
    ):
        assert key in env_example
        assert hasattr(__import__("app.config", fromlist=[key]), key)
