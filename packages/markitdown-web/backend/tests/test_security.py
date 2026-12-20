import asyncio
from ipaddress import ip_network
from unittest.mock import AsyncMock

from starlette.requests import Request

from app import security
from app.main import websocket_endpoint
from app.security import (
    OWNER_COOKIE_NAME,
    OwnerSessionMiddleware,
    get_client_ip,
    get_scope_client_ip,
    owner_id_from_token,
)


def _request(*, peer="203.0.113.10", headers=None, scheme="http"):
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "raw_path": b"/",
            "query_string": b"",
            "headers": headers or [],
            "client": (peer, 12345),
            "server": ("testserver", 80),
            "scheme": scheme,
        }
    )


def test_untrusted_peer_cannot_spoof_forwarded_for():
    request = _request(headers=[(b"x-forwarded-for", b"198.51.100.7")])
    assert get_client_ip(request) == "203.0.113.10"


def test_trusted_proxy_uses_rightmost_untrusted_hop():
    request = _request(
        peer="127.0.0.1",
        headers=[(b"x-forwarded-for", b"198.51.100.7, 127.0.0.1")],
    )
    assert get_client_ip(request) == "198.51.100.7"


def test_trusted_proxy_uses_real_ip_when_forwarded_chain_absent():
    request = _request(peer="127.0.0.1", headers=[(b"x-real-ip", b"198.51.100.8")])
    assert get_client_ip(request) == "198.51.100.8"


def test_two_layer_proxy_returns_real_client_ip_not_docker_gateway(monkeypatch):
    """Outer OpenResty resolves the IP; inner nginx passes XFF through unchanged."""
    monkeypatch.setattr(
        security, "TRUSTED_PROXY_NETWORKS", [ip_network("10.89.0.10/32")]
    )
    request = _request(
        peer="10.89.0.10",
        headers=[
            (b"x-forwarded-for", b"203.0.113.50"),
            (b"x-real-ip", b"203.0.113.50"),
            (b"x-forwarded-proto", b"https"),
        ],
    )
    assert get_client_ip(request) == "203.0.113.50"


def test_all_trusted_forwarded_chain_never_returns_leftmost_entry(monkeypatch):
    """A fully trusted chain must not echo a client-controlled left-most hop."""
    monkeypatch.setattr(
        security,
        "TRUSTED_PROXY_NETWORKS",
        [ip_network("10.89.0.0/24"), ip_network("127.0.0.0/8")],
    )
    request = _request(
        peer="10.89.0.10",
        headers=[(b"x-forwarded-for", b"10.89.0.1, 127.0.0.1")],
    )
    assert get_scope_client_ip(request.scope) == "10.89.0.10"


def test_owner_tokens_are_hashed_and_validated():
    token = "a" * 43
    assert owner_id_from_token(token) == owner_id_from_token(token)
    assert len(owner_id_from_token(token)) == 64
    assert owner_id_from_token("too-short") is None
    assert owner_id_from_token("!" * 43) is None


def test_owner_middleware_issues_cookie_and_sets_state():
    captured = {}

    async def app(scope, receive, send):
        captured["owner_id"] = scope["state"]["owner_id"]
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"text/plain")],
            }
        )
        await send({"type": "http.response.body", "body": b"ok"})

    messages = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        messages.append(message)

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "raw_path": b"/",
        "query_string": b"",
        "headers": [],
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
        "scheme": "http",
    }
    asyncio.run(OwnerSessionMiddleware(app)(scope, receive, send))

    assert captured["owner_id"]
    headers = messages[0]["headers"]
    cookie = next(value for key, value in headers if key == b"set-cookie")
    assert cookie.startswith(f"{OWNER_COOKIE_NAME}=".encode())
    assert b"HttpOnly" in cookie
    assert b"SameSite=Lax" in cookie


def test_websocket_without_owner_is_closed_before_connect():
    ws = AsyncMock()
    ws.headers = {"origin": "https://markdown.906100.xyz"}
    ws.scope = {"state": {"owner_id": None}}
    asyncio.run(websocket_endpoint(ws, "task-1"))
    ws.close.assert_awaited_once_with(code=1008)
