from pathlib import Path

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.api.auth import router as auth_router
from app.db import auth as auth_db
from app.db import database as db
from app.security import AuthMiddleware, hash_password, require_auth, verify_password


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


def test_expired_sessions_are_removed(auth_app):
    client = TestClient(auth_app)
    _register(client, "alice@example.com")
    conn = db.get_db()
    conn.execute("UPDATE sessions SET expires_at='2000-01-01T00:00:00+00:00'")
    conn.commit()
    conn.close()
    assert auth_db.delete_expired_sessions() == 1
    assert client.get("/api/v1/protected").status_code == 401
