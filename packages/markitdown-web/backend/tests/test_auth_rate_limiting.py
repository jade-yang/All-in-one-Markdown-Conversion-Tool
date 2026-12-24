import asyncio
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import security
from app.api.auth import router as auth_router
from app.db import database as db
from app.security import (
    DUMMY_PASSWORD_HASH,
    AuthMiddleware,
    PasswordHashSaturated,
    verify_password,
)
from app.services import auth_limiter
from app.services.auth_limiter import AuthRateLimited, LoginAttempt


@pytest.fixture
def auth_app(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", Path(tmp_path) / "db" / "test.db")
    db.init_db()
    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.include_router(auth_router, prefix="/api/v1/auth")

    @app.get("/api/v1/protected")
    async def protected():
        return {"ok": True}

    return app


@pytest.fixture
def clock(monkeypatch):
    current = [10_000.0]
    monkeypatch.setattr(auth_limiter, "_now", lambda: current[0])
    return current


def _register(client: TestClient, email: str):
    return client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "correct-horse-battery",
            "display_name": email.split("@")[0],
        },
    )


def _login(client: TestClient, email: str, password: str = "correct-horse-battery"):
    return client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )


def test_login_failures_lock_account_with_retry_after_and_recover(auth_app, clock):
    client = TestClient(auth_app)
    assert _register(client, "alice@example.com").status_code == 201

    for _ in range(4):
        response = _login(client, "alice@example.com", "wrong-password")
        assert response.status_code == 401
        assert response.json() == {"detail": "Invalid email or password"}

    locked = _login(client, "alice@example.com", "wrong-password")
    assert locked.status_code == 429
    assert locked.headers["retry-after"] == "60"
    assert "Too many failed sign-in attempts" in locked.json()["detail"]

    still_locked = _login(client, "alice@example.com", "wrong-password")
    assert still_locked.status_code == 429
    assert 1 <= int(still_locked.headers["retry-after"]) <= 60

    clock[0] += 61
    recovered = _login(client, "alice@example.com")
    assert recovered.status_code == 200
    assert client.get("/api/v1/protected").status_code == 200


def test_correct_login_probe_recovers_during_lockout(auth_app, clock):
    client = TestClient(auth_app)
    assert _register(client, "alice@example.com").status_code == 201
    for _ in range(4):
        assert _login(client, "alice@example.com", "wrong-password").status_code == 401
    assert _login(client, "alice@example.com", "wrong-password").status_code == 429

    # One probe is admitted while locked; the right password clears the lock.
    assert _login(client, "alice@example.com").status_code == 200


def test_failed_probe_throttles_until_lock_expires(auth_app, clock):
    client = TestClient(auth_app)
    assert _register(client, "alice@example.com").status_code == 201
    for _ in range(4):
        assert _login(client, "alice@example.com", "wrong-password").status_code == 401
    assert _login(client, "alice@example.com", "wrong-password").status_code == 429

    clock[0] += 10
    failed_probe = _login(client, "alice@example.com", "wrong-password")
    assert failed_probe.status_code == 429
    assert failed_probe.headers["retry-after"] == "50"
    # Probe consumed: a correct password must wait out the remaining lock.
    while_locked = _login(client, "alice@example.com")
    assert while_locked.status_code == 429
    assert 1 <= int(while_locked.headers["retry-after"]) <= 50

    clock[0] += 51
    assert _login(client, "alice@example.com").status_code == 200


def test_successful_login_clears_failure_counter(auth_app, clock):
    client = TestClient(auth_app)
    assert _register(client, "alice@example.com").status_code == 201
    for _ in range(3):
        assert _login(client, "alice@example.com", "wrong-password").status_code == 401
    assert _login(client, "alice@example.com").status_code == 200
    for _ in range(4):
        assert _login(client, "alice@example.com", "wrong-password").status_code == 401
    # Four failures since the reset stay below the threshold; the fifth locks.
    assert _login(client, "alice@example.com", "wrong-password").status_code == 429


def test_concurrent_failure_burst_cannot_bypass_failure_budget(clock):
    def attempt(_):
        try:
            return auth_limiter.begin_login_attempt("203.0.113.1", "a@example.com")
        except AuthRateLimited as exc:
            return exc

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(attempt, range(10)))
    admitted = [item for item in results if isinstance(item, LoginAttempt)]
    assert len(admitted) == auth_limiter.AUTH_MAX_FAILED_LOGINS
    assert all(
        isinstance(item, AuthRateLimited) for item in results if item not in admitted
    )

    retry_values = [auth_limiter.record_login_failure(item) for item in admitted]
    assert retry_values[-1] == 60
    # The account is now locked: one recovery probe is allowed, then rejected.
    probe = auth_limiter.begin_login_attempt("203.0.113.1", "a@example.com")
    assert probe.locked_probe is True
    with pytest.raises(AuthRateLimited) as exc_info:
        auth_limiter.begin_login_attempt("203.0.113.1", "a@example.com")
    assert exc_info.value.retry_after == 60
    auth_limiter.abandon_login_attempt(probe)


def test_login_ip_limit_returns_429_with_retry_after(auth_app, clock, monkeypatch):
    monkeypatch.setattr(auth_limiter, "AUTH_LOGIN_IP_LIMIT", 2)
    monkeypatch.setattr(auth_limiter, "AUTH_IP_WINDOW_SECONDS", 60)
    client = TestClient(auth_app)
    assert _register(client, "alice@example.com").status_code == 201

    assert _login(client, "alice@example.com", "wrong-password").status_code == 401
    assert _login(client, "alice@example.com", "wrong-password").status_code == 401
    limited = _login(client, "alice@example.com")
    assert limited.status_code == 429
    assert limited.headers["retry-after"] == "60"

    clock[0] += 61
    assert _login(client, "alice@example.com").status_code == 200


def test_register_ip_limit_returns_429_with_retry_after(auth_app, clock, monkeypatch):
    monkeypatch.setattr(auth_limiter, "AUTH_REGISTER_IP_LIMIT", 2)
    monkeypatch.setattr(auth_limiter, "AUTH_IP_WINDOW_SECONDS", 60)
    client = TestClient(auth_app)
    assert _register(client, "a@example.com").status_code == 201
    assert _register(client, "b@example.com").status_code == 201
    limited = _register(client, "c@example.com")
    assert limited.status_code == 429
    assert limited.headers["retry-after"] == "60"

    clock[0] += 61
    assert _register(client, "c@example.com").status_code == 201


def test_unknown_email_uses_dummy_hash_for_constant_work(auth_app):
    client = TestClient(auth_app)
    with patch(
        "app.api.auth.verify_password_async", new_callable=AsyncMock, return_value=False
    ) as verify:
        response = _login(client, "nobody@example.com", "some-password")
    assert response.status_code == 401
    verify.assert_awaited_once()
    args, kwargs = verify.call_args
    assert args[0] == "some-password"
    assert args[1] == DUMMY_PASSWORD_HASH
    assert kwargs["priority"] == "login"
    assert verify_password("some-password", DUMMY_PASSWORD_HASH) is False


def test_password_hashing_runs_off_the_event_loop(monkeypatch):
    def slow_hash(password):
        time.sleep(0.12)
        return "hashed"

    monkeypatch.setattr(security, "hash_password", slow_hash)

    async def run():
        ticks = 0

        async def ticker():
            nonlocal ticks
            for _ in range(5):
                await asyncio.sleep(0.02)
                ticks += 1

        result, _ = await asyncio.gather(
            security.hash_password_async("password", priority="register"), ticker()
        )
        return result, ticks

    result, ticks = asyncio.run(run())
    assert result == "hashed"
    assert ticks >= 3


def test_password_hash_gate_is_bounded_and_fails_fast(monkeypatch):
    monkeypatch.setattr(security, "AUTH_HASH_MAX_CONCURRENCY", 1)
    monkeypatch.setattr(security, "AUTH_HASH_MAX_QUEUE", 1)
    monkeypatch.setattr(security, "AUTH_HASH_WAIT_TIMEOUT_SECONDS", 0.05)

    def slow_hash(password):
        time.sleep(0.25)
        return "hashed"

    monkeypatch.setattr(security, "hash_password", slow_hash)

    async def run():
        return await asyncio.gather(
            *(security.hash_password_async(f"p{i}") for i in range(3)),
            return_exceptions=True,
        )

    started = time.monotonic()
    results = asyncio.run(run())
    elapsed = time.monotonic() - started
    assert results.count("hashed") == 1
    saturated = [item for item in results if isinstance(item, PasswordHashSaturated)]
    assert len(saturated) == 2
    assert all(item.retry_after >= 1 for item in saturated)
    assert elapsed < 1.0


def test_saturated_hash_gate_maps_to_503_with_retry_after(auth_app):
    client = TestClient(auth_app)
    with patch(
        "app.api.auth.hash_password_async",
        new_callable=AsyncMock,
        side_effect=PasswordHashSaturated(),
    ):
        response = _register(client, "alice@example.com")
    assert response.status_code == 503
    assert response.headers["retry-after"] == "2"
    assert "temporarily busy" in response.json()["detail"]


def test_locked_account_state_survives_account_key_flood(clock, monkeypatch):
    monkeypatch.setattr(auth_limiter, "AUTH_MAX_TRACKED_KEYS", 3)
    monkeypatch.setattr(auth_limiter, "AUTH_LOGIN_IP_LIMIT", 1000)
    victim = auth_limiter._account_key("victim@example.com")
    for _ in range(5):
        attempt = auth_limiter.begin_login_attempt("203.0.113.1", "victim@example.com")
        auth_limiter.record_login_failure(attempt)

    for index in range(10):
        try:
            attempt = auth_limiter.begin_login_attempt(
                "203.0.113.1", f"flood-{index}@example.com"
            )
        except AuthRateLimited:
            continue
        auth_limiter.record_login_failure(attempt)

    assert len(auth_limiter._accounts) <= 3
    assert victim in auth_limiter._accounts
    assert auth_limiter._accounts[victim].locked_until > clock[0]
