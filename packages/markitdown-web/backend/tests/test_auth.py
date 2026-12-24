import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from starlette.requests import Request
from starlette.responses import Response

from app.api import auth as auth_api
from app.api.auth import router as auth_router
from app.db import auth as auth_db
from app.db import database as db
from app.security import AuthMiddleware, hash_password, require_auth, verify_password
from app.ws.manager import WSManager


@pytest.fixture
def auth_app(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", Path(tmp_path) / "db" / "test.db")
    db.init_db()
    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.include_router(auth_router, prefix="/api/v1/auth")

    @app.get("/api/v1/protected")
    async def protected(principal=Depends(require_auth)):
        return {"user_id": principal.user_id, "tenant_id": principal.tenant_id}

    return app


def _register(client: TestClient, email: str, tenant_name: str = "Workspace"):
    return client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "correct-horse-battery",
            "display_name": email.split("@")[0],
            "tenant_name": tenant_name,
        },
    )


@pytest.mark.parametrize(
    "email",
    [
        "a@[127.0.0.1]",
        "x@1.2.3.4",
        "a\x01b@example.com",
        "a\x7fb@example.com",
        "a..b@example.com",
        ".a@example.com",
        "a.@example.com",
        "a@example..com",
        "a@-example.com",
        "a@example-.com",
        "a@example.com.",
        "plainaddress",
        "a b@example.com",
        "a@example",
    ],
)
def test_register_rejects_malformed_email_addresses(auth_app, email):
    client = TestClient(auth_app)
    response = _register(client, email)
    assert response.status_code == 422
    assert response.json() == {"detail": "Invalid email address"}


@pytest.mark.parametrize(
    "email",
    [
        "user@example.com",
        "first.last+tag@sub.example.co.uk",
        "user_name@example.io",
    ],
)
def test_register_accepts_normal_email_addresses(auth_app, email):
    client = TestClient(auth_app)
    response = _register(client, email)
    assert response.status_code == 201, response.text
    assert response.json()["user"]["email"] == email.lower()


def test_password_hashing_is_salted_and_verifiable():
    first = hash_password("correct-horse-battery")
    second = hash_password("correct-horse-battery")
    assert first != second
    assert verify_password("correct-horse-battery", first)
    assert not verify_password("wrong-password", first)
    assert not verify_password("correct-horse-battery", "invalid")


def test_register_login_me_and_logout(auth_app):
    client = TestClient(auth_app)
    response = _register(client, "alice@example.com")
    assert response.status_code == 201
    payload = response.json()
    assert payload["active_tenant"]["role"] == "owner"
    assert client.cookies.get("markitdown_session")

    token = payload["access_token"]
    conn = db.get_db()
    stored = conn.execute("SELECT token_hash FROM sessions").fetchone()[0]
    conn.close()
    assert stored != token
    assert len(stored) == 64

    assert (
        client.get("/api/v1/protected").json()["tenant_id"]
        == payload["active_tenant"]["id"]
    )
    assert client.get("/api/v1/auth/me").json()["user"]["email"] == "alice@example.com"
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.get("/api/v1/protected").status_code == 401

    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": "alice@example.com", "password": "wrong-password"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": "alice@example.com", "password": "correct-horse-battery"},
        ).status_code
        == 200
    )


def test_tenant_header_cannot_cross_membership_boundary(auth_app):
    alice = TestClient(auth_app)
    bob = TestClient(auth_app)
    alice_payload = _register(alice, "alice@example.com", "Alice Workspace").json()
    bob_payload = _register(bob, "bob@example.com", "Bob Workspace").json()

    denied = alice.get(
        "/api/v1/protected",
        headers={"X-Tenant-ID": bob_payload["active_tenant"]["id"]},
    )
    assert denied.status_code == 403
    assert (
        alice.get("/api/v1/protected").json()["tenant_id"]
        == alice_payload["active_tenant"]["id"]
    )
    assert (
        bob.get("/api/v1/protected").json()["tenant_id"]
        == bob_payload["active_tenant"]["id"]
    )


def test_logout_revokes_all_sessions_for_the_account_only(auth_app):
    first = TestClient(auth_app)
    second = TestClient(auth_app)
    other = TestClient(auth_app)
    first_payload = _register(first, "alice@example.com").json()
    second_payload = (
        second.post(
            "/api/v1/auth/login",
            json={
                "email": "alice@example.com",
                "password": "correct-horse-battery",
            },
        )
    ).json()
    _register(other, "bob@example.com")
    assert first_payload["access_token"] != second_payload["access_token"]

    logout = second.post("/api/v1/auth/logout")
    assert logout.status_code == 200
    assert logout.json() == {"ok": True}
    # Both alice sessions are gone; bob is untouched.
    assert first.get("/api/v1/protected").status_code == 401
    assert second.get("/api/v1/protected").status_code == 401
    assert other.get("/api/v1/protected").status_code == 200
    # Re-authentication after account-wide logout still works.
    assert (
        first.post(
            "/api/v1/auth/login",
            json={"email": "alice@example.com", "password": "correct-horse-battery"},
        ).status_code
        == 200
    )
    assert first.get("/api/v1/protected").status_code == 200


def test_logout_is_idempotent_without_or_with_invalid_token(auth_app):
    anonymous = TestClient(auth_app)
    no_token = anonymous.post("/api/v1/auth/logout")
    assert no_token.status_code == 200
    assert no_token.json() == {"ok": True}
    set_cookie = no_token.headers.get("set-cookie", "").lower()
    assert "markitdown_session=" in set_cookie
    assert "max-age=0" in set_cookie
    assert "path=/" in set_cookie
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie

    invalid = anonymous.post(
        "/api/v1/auth/logout", headers={"Authorization": "Bearer " + "a" * 43}
    )
    assert invalid.status_code == 200
    assert invalid.json() == {"ok": True}


def test_logout_revoked_token_is_idempotent_and_clears_cookie(auth_app):
    client = TestClient(auth_app)
    token = _register(client, "alice@example.com").json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    first = client.post("/api/v1/auth/logout", headers=headers)
    assert first.status_code == 200
    assert "max-age=0" in first.headers.get("set-cookie", "").lower()
    second = client.post("/api/v1/auth/logout", headers=headers)
    assert second.status_code == 200
    assert second.json() == {"ok": True}
    assert "max-age=0" in second.headers.get("set-cookie", "").lower()
    assert client.get("/api/v1/protected", headers=headers).status_code == 401


def test_delete_user_sessions_removes_every_session_row(auth_app):
    client = TestClient(auth_app)
    payload = _register(client, "alice@example.com").json()
    for _ in range(2):
        assert (
            client.post(
                "/api/v1/auth/login",
                json={
                    "email": "alice@example.com",
                    "password": "correct-horse-battery",
                },
            ).status_code
            == 200
        )
    conn = db.get_db()
    user_id = conn.execute("SELECT user_id FROM sessions LIMIT 1").fetchone()[0]
    assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 3
    conn.close()
    assert user_id == payload["user"]["id"]
    assert auth_db.delete_user_sessions(user_id) == 3
    conn = db.get_db()
    assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0
    conn.close()


def test_expired_sessions_are_removed(auth_app):
    client = TestClient(auth_app)
    _register(client, "alice@example.com")
    conn = db.get_db()
    conn.execute("UPDATE sessions SET expires_at='2000-01-01T00:00:00+00:00'")
    conn.commit()
    conn.close()
    assert auth_db.delete_expired_sessions() == 1
    assert client.get("/api/v1/protected").status_code == 401


@pytest.mark.parametrize(
    "token_header",
    [
        b"Bearer \xe9",
        b"Bearer \xe4\xb8\xad",
        b"Bearer " + b"a" * 1000,
        b"Bearer " + b"a" * 42 + b"!",
        b"Bearer " + b"a" * 42 + b".",
        b"Bearer   " + b"a" * 43,
    ],
)
def test_logout_rejects_malformed_tokens_idempotently(auth_app, token_header):
    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/auth/logout",
            "raw_path": b"/api/v1/auth/logout",
            "query_string": b"",
            "headers": [(b"authorization", token_header)],
            "client": ("127.0.0.1", 1234),
            "server": ("testserver", 80),
            "scheme": "http",
        }
    )
    response = Response()
    result = asyncio.run(auth_api.logout(response, request))
    assert result == {"ok": True}
    assert response.status_code == 200
    assert "max-age=0" in response.headers["set-cookie"].lower()
    assert "markitdown_session=" in response.headers["set-cookie"].lower()


def test_logout_closes_live_websockets_for_all_account_sessions(auth_app):
    first = TestClient(auth_app)
    second = TestClient(auth_app)
    payload = _register(first, "alice@example.com").json()
    assert (
        second.post(
            "/api/v1/auth/login",
            json={
                "email": "alice@example.com",
                "password": "correct-horse-battery",
            },
        ).status_code
        == 200
    )
    conn = db.get_db()
    session_ids = {
        row["token_hash"] for row in conn.execute("SELECT token_hash FROM sessions")
    }
    conn.close()
    assert len(session_ids) == 2

    with patch.object(
        auth_api.ws_manager, "close_sessions", new_callable=AsyncMock
    ) as close:
        response = second.post(
            "/api/v1/auth/logout",
            headers={"Authorization": f"Bearer {payload['access_token']}"},
        )
    assert response.status_code == 200
    close.assert_awaited_once()
    assert set(close.await_args.args[0]) == session_ids
    conn = db.get_db()
    assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0
    conn.close()


def test_login_accepts_legacy_malformed_email_while_register_rejects(auth_app):
    client = TestClient(auth_app)
    legacy_email = ".a@example.com"
    assert _register(client, legacy_email).status_code == 422

    auth_db.create_user_with_tenant(
        email=legacy_email,
        display_name="Legacy",
        password_hash=hash_password("correct-horse-battery"),
        tenant_name="Legacy Workspace",
    )
    response = client.post(
        "/api/v1/auth/login",
        json={"email": legacy_email, "password": "correct-horse-battery"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["user"]["email"] == legacy_email

    missing = client.post(
        "/api/v1/auth/login",
        json={"email": "a..b@example.com", "password": "wrong-password"},
    )
    assert missing.status_code == 401


def test_ws_manager_close_sessions_closes_only_matching_sockets():
    manager = WSManager()
    ws_one = AsyncMock()
    ws_two = AsyncMock()
    asyncio.run(
        manager.connect(
            "task-1", ws_one, owner_id="tenant-1", client_ip="1.1.1.1", session_id="s1"
        )
    )
    asyncio.run(
        manager.connect(
            "task-2", ws_two, owner_id="tenant-1", client_ip="1.1.1.1", session_id="s2"
        )
    )
    asyncio.run(manager.close_sessions(["s1"]))
    ws_one.close.assert_awaited_once()
    ws_two.close.assert_not_awaited()
    assert "task-1" not in manager.connections
    assert "task-2" in manager.connections
    assert manager._owner_counts["tenant-1"] == 1
    assert manager._ip_counts["1.1.1.1"] == 1
