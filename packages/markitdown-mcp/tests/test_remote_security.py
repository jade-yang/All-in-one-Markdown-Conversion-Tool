import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from starlette.requests import Request

from markitdown_mcp import __main__ as mcp_main


def _request(authorization=None):
    headers = []
    if authorization is not None:
        headers.append((b"authorization", authorization.encode()))
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/mcp",
            "raw_path": b"/mcp",
            "query_string": b"",
            "headers": headers,
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
            "scheme": "http",
        }
    )


def test_bearer_auth_rejects_missing_and_wrong_credentials():
    async def app(scope, receive, send):
        raise AssertionError("wrapped app must not be called")

    middleware = mcp_main.BearerAuthMiddleware(app, "secret-token")
    for authorization in (None, "Basic secret-token", "Bearer wrong-token"):
        messages = []

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            messages.append(message)

        asyncio.run(middleware(_request(authorization).scope, receive, send))
        assert messages[0]["status"] == 401
        assert (b"www-authenticate", b"Bearer") in messages[0]["headers"]


def test_bearer_auth_accepts_valid_credentials():
    called = False

    async def app(scope, receive, send):
        nonlocal called
        called = True

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        pass

    middleware = mcp_main.BearerAuthMiddleware(app, "secret-token")
    asyncio.run(middleware(_request("Bearer secret-token").scope, receive, send))
    assert called is True


def test_remote_mode_rejects_file_uri_before_constructing_converter(monkeypatch):
    converter = Mock(side_effect=AssertionError("converter must not be constructed"))
    monkeypatch.setattr(mcp_main, "MarkItDown", converter)
    with pytest.raises(ValueError, match="file: URIs are disabled"):
        mcp_main._convert_uri("file:///etc/passwd", remote_mode=True)
    converter.assert_not_called()


def test_local_mode_keeps_file_uri_support(monkeypatch):
    instance = Mock()
    instance.convert_uri.return_value = SimpleNamespace(markdown="local result")
    monkeypatch.setattr(mcp_main, "MarkItDown", Mock(return_value=instance))
    result = mcp_main._convert_uri("file:///tmp/example.txt", remote_mode=False)
    assert result == "local result"
    instance.convert_uri.assert_called_once_with("file:///tmp/example.txt")


def test_remote_http_uses_safe_downloader_and_stream_conversion(monkeypatch):
    resource = mcp_main.DownloadedResource(
        content=b"hello",
        final_url="https://example.com/final",
        headers={"content-type": "text/plain; charset=utf-8"},
    )
    downloader = Mock()
    downloader.download.return_value = resource
    monkeypatch.setattr(mcp_main, "SafeHttpDownloader", Mock(return_value=downloader))

    instance = Mock()
    instance.convert_stream.return_value = SimpleNamespace(markdown="remote result")
    monkeypatch.setattr(mcp_main, "MarkItDown", Mock(return_value=instance))

    result = mcp_main._convert_uri("https://example.com/start", remote_mode=True)
    assert result == "remote result"
    downloader.download.assert_called_once_with("https://example.com/start")
    kwargs = instance.convert_stream.call_args.kwargs
    assert kwargs["stream_info"].url == "https://example.com/final"
    assert kwargs["stream_info"].mimetype == "text/plain"


def test_remote_app_requires_auth_token():
    server = mcp_main.create_mcp_server(remote_mode=True)
    with pytest.raises(ValueError, match="requires"):
        mcp_main.create_starlette_app(server._lowlevel_server, auth_token="")


def test_remote_app_debug_is_always_disabled():
    server = mcp_main.create_mcp_server(remote_mode=True)
    app = mcp_main.create_starlette_app(
        server._lowlevel_server, auth_token="secret-token"
    )
    assert app.debug is False
