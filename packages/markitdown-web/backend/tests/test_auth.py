import asyncio
import concurrent.futures
import hashlib
import os
import threading
import time
from pathlib import Path

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app import security
from app.api.auth import router as auth_router
from app.db import auth as auth_db
from app.db import database as db
from app.security import AuthMiddleware, hash_password, require_auth, verify_password
from app.services import auth_limiter


@pytest.fixture(autouse=True)
def _reset_auth_limiter():
    auth_limiter.reset_auth_limits()
    yield
    auth_limiter.reset_auth_limits()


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


def _register(
    client: TestClient, email: str, tenant_name: str = "Workspace"
):
    return client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "correct-horse-battery",
            "display_name": email.split("@")[0],
            "tenant_name": tenant_name,
        },
    )


def _login(client: TestClient, email: str, password: str = "correct-horse-battery"):
    return client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )


def _register_and_login(
    client: TestClient, email: str, tenant_name: str = "Workspace"
):
    assert _register(client, email, tenant_name).status_code == 202
    response = _login(client, email)
    assert response.status_code == 200
    return response


def _legacy_hash(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32
    )
    return f"scrypt$16384$8$1${salt.hex()}${digest.hex()}"


def test_password_hashes_use_owasp_scrypt_parameters():
    encoded = hash_password("correct-horse-battery")
    assert encoded.startswith("scrypt$131072$8$1$")
    assert not security.password_needs_rehash(encoded)

    legacy = _legacy_hash("correct-horse-battery")
    assert verify_password("correct-horse-battery", legacy)
    assert not verify_password("wrong-password", legacy)
    assert security.password_needs_rehash(legacy)


def test_password_parser_rejects_out_of_range_or_malformed_params():
    salt = "00" * 16
    digest = "00" * 32
    for encoded in (
        f"scrypt$262144$8$1${salt}${digest}",
        f"scrypt$10000$8$1${salt}${digest}",
        f"scrypt$16384$4$1${salt}${digest}",
        f"scrypt$16384$8$2${salt}${digest}",
        f"scrypt$16384$8$1${salt}",
        "invalid",
    ):
        assert not verify_password("correct-horse-battery", encoded), encoded
        assert security.password_needs_rehash(encoded), encoded


def test_password_hashing_is_salted_and_verifiable():
    first = hash_password("correct-horse-battery")
    second = hash_password("correct-horse-battery")
    assert first != second
    assert verify_password("correct-horse-battery", first)
    assert not verify_password("wrong-password", first)
    assert not verify_password("correct-horse-battery", "invalid")


def test_password_hashing_is_off_loop_and_concurrency_bounded(monkeypatch):
    monkeypatch.setattr(security, "AUTH_HASH_MAX_CONCURRENCY", 2)
    lock = threading.Lock()
    state = {"active": 0, "peak": 0}

    def slow_hash(password: str) -> str:
        with lock:
            state["active"] += 1
            state["peak"] = max(state["peak"], state["active"])
        time.sleep(0.05)
        with lock:
            state["active"] -= 1
        return f"hash:{password}"

    monkeypatch.setattr(security, "hash_password", slow_hash)

    async def scenario():
        ticks = 0

        async def ticker():
            nonlocal ticks
            for _ in range(10):
                await asyncio.sleep(0.01)
                ticks += 1

        hashes, _ = await asyncio.gather(
            asyncio.gather(
                *(security.hash_password_async(str(i)) for i in range(4))
            ),
            ticker(),
        )
        return hashes, ticks

    hashes, ticks = asyncio.run(scenario())
    assert hashes == [f"hash:{i}" for i in range(4)]
    assert state["peak"] == 2
    assert ticks == 10


def _blocking_hash_pair():
    started = threading.Event()
    release = threading.Event()

    def fake_hash(password: str) -> str:
        if password == "active":
            started.set()
            release.wait(5)
        return f"hash:{password}"

    return fake_hash, started, release


def test_password_hash_queue_rejects_saturation_with_retry_after(monkeypatch):
    monkeypatch.setattr(security, "AUTH_HASH_MAX_CONCURRENCY", 1)
    monkeypatch.setattr(security, "AUTH_HASH_MAX_QUEUE", 1)
    monkeypatch.setattr(security, "AUTH_HASH_WAIT_TIMEOUT_SECONDS", 1.0)
    fake_hash, started, release = _blocking_hash_pair()
    calls: list[str] = []

    def recording_hash(password: str) -> str:
        calls.append(password)
        return fake_hash(password)

    monkeypatch.setattr(security, "hash_password", recording_hash)

    async def scenario():
        first = asyncio.create_task(security.hash_password_async("active"))
        await asyncio.to_thread(started.wait, 5)
        second = asyncio.create_task(security.hash_password_async("queued"))
        await asyncio.sleep(0.02)
        with pytest.raises(security.PasswordHashSaturated) as exc_info:
            await security.hash_password_async("rejected")
        assert exc_info.value.retry_after == 2
        release.set()
        assert await first == "hash:active"
        assert await second == "hash:queued"

    asyncio.run(scenario())
    assert calls == ["active", "queued"]


def test_password_hash_queue_wait_times_out(monkeypatch):
    monkeypatch.setattr(security, "AUTH_HASH_MAX_CONCURRENCY", 1)
    monkeypatch.setattr(security, "AUTH_HASH_MAX_QUEUE", 4)
    monkeypatch.setattr(security, "AUTH_HASH_WAIT_TIMEOUT_SECONDS", 0.05)
    fake_hash, started, release = _blocking_hash_pair()
    monkeypatch.setattr(security, "hash_password", fake_hash)

    async def scenario():
        first = asyncio.create_task(security.hash_password_async("active"))
        await asyncio.to_thread(started.wait, 5)
        loop = asyncio.get_running_loop()
        before = loop.time()
        with pytest.raises(security.PasswordHashSaturated) as exc_info:
            await security.hash_password_async("waiter")
        elapsed = loop.time() - before
        assert elapsed < 1.0
        assert exc_info.value.retry_after == 2
        release.set()
        assert await first == "hash:active"

    asyncio.run(scenario())


def test_password_hash_queue_prioritizes_login_and_degrades_register(monkeypatch):
    monkeypatch.setattr(security, "AUTH_HASH_MAX_CONCURRENCY", 1)
    monkeypatch.setattr(security, "AUTH_HASH_MAX_QUEUE", 2)
    monkeypatch.setattr(security, "AUTH_HASH_WAIT_TIMEOUT_SECONDS", 2.0)
    order: list[str] = []
    order_lock = threading.Lock()
    started = threading.Event()
    release = threading.Event()

    def fake_hash(password: str) -> str:
        with order_lock:
            order.append(f"hash:{password}")
        if password == "active":
            started.set()
            release.wait(5)
        return f"hash:{password}"

    def fake_verify(password: str, encoded: str) -> bool:
        with order_lock:
            order.append(f"verify:{password}")
        return False

    monkeypatch.setattr(security, "hash_password", fake_hash)
    monkeypatch.setattr(security, "verify_password", fake_verify)

    async def scenario():
        active = asyncio.create_task(
            security.hash_password_async("active", priority="register")
        )
        await asyncio.to_thread(started.wait, 5)
        queued_register = asyncio.create_task(
            security.hash_password_async("register-wait", priority="register")
        )
        await asyncio.sleep(0.02)
        with pytest.raises(security.PasswordHashSaturated):
            await security.hash_password_async("register-degraded", priority="register")
        queued_login = asyncio.create_task(
            security.verify_password_async("login-wait", "encoded")
        )
        await asyncio.sleep(0.02)
        release.set()
        await asyncio.gather(active, queued_register, queued_login)

    asyncio.run(scenario())
    assert order == [
        "hash:active",
        "verify:login-wait",
        "hash:register-wait",
    ]


def test_auth_hash_saturation_returns_503_with_retry_after(auth_app, monkeypatch):
    client = TestClient(auth_app)

    async def saturated(*args, **kwargs):
        raise security.PasswordHashSaturated()

    monkeypatch.setattr("app.api.auth.hash_password_async", saturated)
    monkeypatch.setattr("app.api.auth.verify_password_async", saturated)
    register = _register(client, "alice@example.com")
    assert register.status_code == 503
    assert register.headers["Retry-After"] == "2"
    login = _login(client, "alice@example.com", "wrong-password")
    assert login.status_code == 503
    assert login.headers["Retry-After"] == "2"
    assert all(state.in_flight == 0 for state in auth_limiter._accounts.values())


def test_register_login_me_and_logout(auth_app):
    client = TestClient(auth_app)
    response = _register(client, "alice@example.com")
    assert response.status_code == 202
    assert set(response.json()) == {"detail"}
    assert "markitdown_session" not in response.cookies
    assert client.cookies.get("markitdown_session") is None

    login = _login(client, "alice@example.com")
    assert login.status_code == 200
    payload = login.json()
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

    assert _login(client, "alice@example.com", "wrong-password").status_code == 401
    assert _login(client, "alice@example.com").status_code == 200


def test_register_response_is_generic_for_new_and_existing_email(auth_app):
    client = TestClient(auth_app)
    first = _register(client, "alice@example.com")
    assert first.status_code == 202
    duplicate = _register(client, "alice@example.com", "Other Workspace")
    assert duplicate.status_code == 202
    assert duplicate.json() == first.json()
    assert "markitdown_session" not in duplicate.cookies
    assert client.cookies.get("markitdown_session") is None

    conn = db.get_db()
    users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    sessions = conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
    conn.close()
    assert users == 1
    assert sessions == 0
    assert _login(client, "alice@example.com").status_code == 200


def test_login_unknown_email_runs_dummy_password_hash(auth_app, monkeypatch):
    client = TestClient(auth_app)
    _register_and_login(client, "alice@example.com")
    assert client.post("/api/v1/auth/logout").status_code == 200
    seen: list[str] = []

    def spy_verify(password: str, encoded: str) -> bool:
        seen.append(encoded)
        return False

    monkeypatch.setattr(security, "verify_password", spy_verify)
    unknown = _login(client, "nobody@example.com", "wrong-password")
    assert unknown.status_code == 401
    assert unknown.json() == {"detail": "Invalid email or password"}
    assert seen == [security.DUMMY_PASSWORD_HASH]

    repo_user = auth_db.get_user_by_email("alice@example.com")
    seen.clear()
    known = _login(client, "alice@example.com", "wrong-password")
    assert known.status_code == 401
    assert known.json() == unknown.json()
    assert seen == [repo_user["password_hash"]]
    assert security.DUMMY_PASSWORD_HASH != repo_user["password_hash"]


def test_successful_login_upgrades_legacy_password_hash(auth_app):
    client = TestClient(auth_app)
    _register_and_login(client, "alice@example.com")
    assert client.post("/api/v1/auth/logout").status_code == 200
    legacy = _legacy_hash("correct-horse-battery")
    conn = db.get_db()
    conn.execute(
        "UPDATE users SET password_hash=? WHERE email=?", (legacy, "alice@example.com")
    )
    conn.commit()
    conn.close()

    assert _login(client, "alice@example.com").status_code == 200
    upgraded = auth_db.get_user_by_email("alice@example.com")["password_hash"]
    assert upgraded != legacy
    assert upgraded.startswith("scrypt$131072$8$1$")
    assert not security.password_needs_rehash(upgraded)
    assert verify_password("correct-horse-battery", upgraded)
    assert _login(client, "alice@example.com").status_code == 200


def test_legacy_failed_login_still_runs_current_dummy_hash(auth_app, monkeypatch):
    client = TestClient(auth_app)
    _register_and_login(client, "alice@example.com")
    assert client.post("/api/v1/auth/logout").status_code == 200
    legacy = _legacy_hash("correct-horse-battery")
    conn = db.get_db()
    conn.execute(
        "UPDATE users SET password_hash=? WHERE email=?", (legacy, "alice@example.com")
    )
    conn.commit()
    conn.close()
    seen: list[str] = []

    def spy_verify(password: str, encoded: str) -> bool:
        seen.append(encoded)
        return False

    monkeypatch.setattr(security, "verify_password", spy_verify)
    response = _login(client, "alice@example.com", "wrong-password")
    assert response.status_code == 401
    assert seen == [legacy, security.DUMMY_PASSWORD_HASH]


def test_tenant_header_cannot_cross_membership_boundary(auth_app):
    alice = TestClient(auth_app)
    bob = TestClient(auth_app)
    alice_payload = _register_and_login(
        alice, "alice@example.com", "Alice Workspace"
    ).json()
    bob_payload = _register_and_login(bob, "bob@example.com", "Bob Workspace").json()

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
    _register_and_login(client, "alice@example.com")
    conn = db.get_db()
    conn.execute("UPDATE sessions SET expires_at='2000-01-01T00:00:00+00:00'")
    conn.commit()
    conn.close()
    assert auth_db.delete_expired_sessions() == 1
    assert client.get("/api/v1/protected").status_code == 401


def test_auth_limiter_account_cache_is_lru(monkeypatch):
    monkeypatch.setattr(auth_limiter, "_MAX_TRACKED_ACCOUNT_KEYS", 3)
    monkeypatch.setattr(auth_limiter, "AUTH_LOGIN_IP_LIMIT", 1000)
    for name in ("a", "b", "c"):
        attempt = auth_limiter.begin_login_attempt("198.51.100.1", f"{name}@example.com")
        auth_limiter.record_login_failure(attempt)
    # Accessing "a" refreshes it in the LRU order.
    attempt = auth_limiter.begin_login_attempt("198.51.100.1", "a@example.com")
    auth_limiter.abandon_login_attempt(attempt)
    attempt = auth_limiter.begin_login_attempt("198.51.100.1", "d@example.com")
    auth_limiter.record_login_failure(attempt)
    assert len(auth_limiter._accounts) == 3
    assert auth_limiter._account_key("a@example.com") in auth_limiter._accounts
    assert auth_limiter._account_key("d@example.com") in auth_limiter._accounts
    assert auth_limiter._account_key("b@example.com") not in auth_limiter._accounts


def test_auth_limiter_eviction_preserves_locked_account(monkeypatch):
    monkeypatch.setattr(auth_limiter, "_MAX_TRACKED_ACCOUNT_KEYS", 3)
    monkeypatch.setattr(auth_limiter, "AUTH_LOGIN_IP_LIMIT", 1000)
    for _ in range(5):
        attempt = auth_limiter.begin_login_attempt(
            "198.51.100.2", "victim@example.com"
        )
        auth_limiter.record_login_failure(attempt)
    victim_key = auth_limiter._account_key("victim@example.com")
    assert auth_limiter._accounts[victim_key].locked_until > auth_limiter._now()
    for index in range(10):
        attempt = auth_limiter.begin_login_attempt(
            "198.51.100.2", f"filler{index}@example.com"
        )
        auth_limiter.record_login_failure(attempt)
    assert len(auth_limiter._accounts) <= 3
    assert victim_key in auth_limiter._accounts
    assert auth_limiter._accounts[victim_key].locked_until > auth_limiter._now()


def test_auth_limiter_ip_cache_is_lru_and_drops_expired(monkeypatch):
    clock = {"now": 1000.0}
    monkeypatch.setattr(auth_limiter, "_now", lambda: clock["now"])
    monkeypatch.setattr(auth_limiter, "_MAX_TRACKED_IP_KEYS", 2)
    monkeypatch.setattr(auth_limiter, "AUTH_LOGIN_IP_LIMIT", 100)
    monkeypatch.setattr(auth_limiter, "AUTH_IP_WINDOW_SECONDS", 10)

    def touch(ip: str) -> None:
        attempt = auth_limiter.begin_login_attempt(ip, "cache@example.com")
        auth_limiter.abandon_login_attempt(attempt)

    touch("198.51.100.10")
    touch("198.51.100.11")
    touch("198.51.100.10")
    touch("198.51.100.12")
    assert ("login", "198.51.100.11") not in auth_limiter._ip_attempts
    assert ("login", "198.51.100.10") in auth_limiter._ip_attempts
    assert ("login", "198.51.100.12") in auth_limiter._ip_attempts

    clock["now"] += 20.0
    touch("198.51.100.13")
    assert list(auth_limiter._ip_attempts) == [("login", "198.51.100.13")]


def test_failed_logins_trigger_account_lockout_with_retry_after(auth_app):
    client = TestClient(auth_app)
    _register_and_login(client, "alice@example.com")
    assert client.post("/api/v1/auth/logout").status_code == 200
    for _ in range(5):
        response = _login(client, "alice@example.com", "wrong-password")
        assert response.status_code == 401
    locked = _login(client, "alice@example.com", "wrong-password")
    assert locked.status_code == 429
    assert int(locked.headers["Retry-After"]) >= 1


def test_correct_password_unlocks_account_during_lockout(auth_app):
    client = TestClient(auth_app)
    _register_and_login(client, "alice@example.com")
    assert client.post("/api/v1/auth/logout").status_code == 200
    for _ in range(5):
        assert _login(client, "alice@example.com", "wrong-password").status_code == 401
    unlocked = _login(client, "alice@example.com")
    assert unlocked.status_code == 200
    assert client.post("/api/v1/auth/logout").status_code == 200
    # The successful probe cleared failures and escalation state.
    for _ in range(4):
        assert _login(client, "alice@example.com", "wrong-password").status_code == 401
    assert _login(client, "alice@example.com").status_code == 200


def test_locked_probe_is_single_use_and_expires(auth_app, monkeypatch):
    clock = {"now": 1000.0}
    monkeypatch.setattr(auth_limiter, "_now", lambda: clock["now"])
    client = TestClient(auth_app)
    _register_and_login(client, "alice@example.com")
    assert client.post("/api/v1/auth/logout").status_code == 200
    for _ in range(5):
        assert _login(client, "alice@example.com", "wrong-password").status_code == 401
    key = auth_limiter._account_key("alice@example.com")
    assert auth_limiter._accounts[key].lock_level == 1

    # One wrong verification probe is allowed during the lock, then throttled.
    wrong_probe = _login(client, "alice@example.com", "wrong-password")
    assert wrong_probe.status_code == 429
    assert int(wrong_probe.headers["Retry-After"]) == 60
    assert auth_limiter._accounts[key].lock_level == 1

    throttled_correct = _login(client, "alice@example.com")
    assert throttled_correct.status_code == 429
    assert int(throttled_correct.headers["Retry-After"]) == 60

    clock["now"] += 61
    assert _login(client, "alice@example.com").status_code == 200


def test_lockout_level_decays_after_quiet_failure_windows(auth_app, monkeypatch):
    clock = {"now": 1000.0}
    monkeypatch.setattr(auth_limiter, "_now", lambda: clock["now"])
    monkeypatch.setattr(auth_limiter, "AUTH_LOCKOUT_BASE_SECONDS", 5)
    monkeypatch.setattr(auth_limiter, "AUTH_FAILURE_WINDOW_SECONDS", 10)
    client = TestClient(auth_app)
    _register_and_login(client, "alice@example.com")
    assert client.post("/api/v1/auth/logout").status_code == 200
    for _ in range(5):
        assert _login(client, "alice@example.com", "wrong-password").status_code == 401
    key = auth_limiter._account_key("alice@example.com")
    state = auth_limiter._accounts[key]
    assert state.lock_level == 1
    assert state.locked_until == 1005.0

    # Two quiet failure windows should decay the escalation to zero, so the
    # next lockout starts again at the base delay rather than escalating.
    clock["now"] += 25.0
    for _ in range(5):
        assert _login(client, "alice@example.com", "wrong-password").status_code == 401
    assert state.lock_level == 1
    assert state.locked_until == 1030.0


def test_concurrent_logins_cannot_bypass_account_lockout_budget(auth_app, monkeypatch):
    setup_client = TestClient(auth_app)
    _register_and_login(setup_client, "alice@example.com")
    assert setup_client.post("/api/v1/auth/logout").status_code == 200

    started_lock = threading.Lock()
    state = {"started": 0}
    five_started = threading.Event()
    release = threading.Event()

    async def slow_verify(password: str, encoded: str) -> bool:
        with started_lock:
            state["started"] += 1
            if state["started"] >= 5:
                five_started.set()
        await asyncio.to_thread(release.wait, 5)
        return False

    monkeypatch.setattr("app.api.auth.verify_password_async", slow_verify)
    workers = 10
    barrier = threading.Barrier(workers)

    def attempt(_):
        client = TestClient(auth_app)
        barrier.wait()
        return _login(client, "alice@example.com", "wrong-password").status_code

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(attempt, i) for i in range(workers)]
        assert five_started.wait(5)
        # Let the other requests hit the limiter while the first five are still
        # in flight, before any failure has been recorded.
        time.sleep(0.5)
        release.set()
        statuses = [future.result(timeout=10) for future in futures]

    # Only AUTH_MAX_FAILED_LOGINS (5) verifications may be admitted; the rest
    # are rejected before spending scrypt work or adding guesses.
    assert state["started"] == 5
    assert statuses.count(401) == 5
    assert statuses.count(429) == workers - 5
    locked = _login(TestClient(auth_app), "alice@example.com", "wrong-password")
    assert locked.status_code == 429
    assert int(locked.headers["Retry-After"]) >= 1


def test_successful_login_resets_failed_attempt_counter(auth_app):
    client = TestClient(auth_app)
    _register_and_login(client, "alice@example.com")
    assert client.post("/api/v1/auth/logout").status_code == 200
    for _ in range(4):
        assert _login(client, "alice@example.com", "wrong-password").status_code == 401
    assert _login(client, "alice@example.com").status_code == 200
    for _ in range(4):
        assert _login(client, "alice@example.com", "wrong-password").status_code == 401
    assert _login(client, "alice@example.com").status_code == 200


def test_registration_is_rate_limited_per_ip(auth_app, monkeypatch):
    monkeypatch.setattr(auth_limiter, "AUTH_REGISTER_IP_LIMIT", 1)
    client = TestClient(auth_app)
    assert _register(client, "alice@example.com").status_code == 202
    limited = _register(client, "bob@example.com")
    assert limited.status_code == 429
    assert int(limited.headers["Retry-After"]) >= 1


def test_login_rotates_and_revokes_presented_session(auth_app):
    client = TestClient(auth_app)
    old_token = _register_and_login(client, "alice@example.com").json()["access_token"]
    rotated = _login(client, "alice@example.com")
    assert rotated.status_code == 200
    new_token = rotated.json()["access_token"]
    assert new_token != old_token
    fresh = TestClient(auth_app)
    assert (
        fresh.get(
            "/api/v1/protected", headers={"Authorization": f"Bearer {old_token}"}
        ).status_code
        == 401
    )
    assert (
        fresh.get(
            "/api/v1/protected", headers={"Authorization": f"Bearer {new_token}"}
        ).status_code
        == 200
    )
