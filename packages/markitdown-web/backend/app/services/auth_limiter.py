"""In-memory brute-force protection for authentication endpoints.

Tracks login / registration attempts per client IP and failed logins per
account. Account failures trigger exponential lockouts and reset on a
successful sign-in. The backend runs as a single uvicorn worker, so an
in-memory bounded store is sufficient; multi-worker deployments would need a
shared (e.g. Redis/SQLite) backend.
"""

from __future__ import annotations

import hashlib
import logging
import math
import threading
import time
from collections import deque
from dataclasses import dataclass

from ..config import (
    AUTH_FAILURE_WINDOW_SECONDS,
    AUTH_IP_WINDOW_SECONDS,
    AUTH_LOCKOUT_BASE_SECONDS,
    AUTH_LOCKOUT_MAX_SECONDS,
    AUTH_LOGIN_IP_LIMIT,
    AUTH_MAX_FAILED_LOGINS,
    AUTH_REGISTER_IP_LIMIT,
)

logger = logging.getLogger(__name__)

_MAX_TRACKED_KEYS = 10_000


class AuthRateLimited(Exception):
    def __init__(
        self,
        retry_after: float,
        message: str = "Too many authentication attempts. Please try again later.",
    ) -> None:
        super().__init__(message)
        self.retry_after = max(1, int(math.ceil(retry_after)))
        self.message = message


@dataclass
class _AccountState:
    failures: int = 0
    window_started: float = 0.0
    locked_until: float = 0.0
    lock_level: int = 0


_lock = threading.Lock()
_ip_attempts: dict[tuple[str, str], deque[float]] = {}
_accounts: dict[str, _AccountState] = {}


def reset_auth_limits() -> None:
    """Clear all in-memory state (used by tests)."""
    with _lock:
        _ip_attempts.clear()
        _accounts.clear()


def _account_key(email: str) -> str:
    return hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()


def _evict_if_full_locked(store: dict) -> None:
    while len(store) >= _MAX_TRACKED_KEYS:
        store.pop(next(iter(store)))


def _consume_ip_attempt_locked(
    action: str, ip: str, limit: int, window: int, now: float
) -> None:
    key = (action, ip)
    attempts = _ip_attempts.get(key)
    if attempts is None:
        _evict_if_full_locked(_ip_attempts)
        attempts = deque()
        _ip_attempts[key] = attempts
    cutoff = now - window
    while attempts and attempts[0] <= cutoff:
        attempts.popleft()
    if len(attempts) >= limit:
        retry_after = attempts[0] + window - now
        logger.warning(
            "Auth IP rate limit exceeded action=%s ip=%s retry_after=%ss",
            action,
            ip,
            max(1, int(math.ceil(retry_after))),
        )
        raise AuthRateLimited(retry_after)
    attempts.append(now)


def begin_login_attempt(ip: str, email: str) -> None:
    """Record a login attempt for the IP and reject locked accounts."""
    now = time.monotonic()
    key = _account_key(email)
    with _lock:
        _consume_ip_attempt_locked(
            "login", ip, AUTH_LOGIN_IP_LIMIT, AUTH_IP_WINDOW_SECONDS, now
        )
        state = _accounts.get(key)
        if state and state.locked_until > now:
            retry_after = state.locked_until - now
            logger.warning(
                "Auth login rejected while account locked account=%s retry_after=%ss",
                key[:12],
                max(1, int(math.ceil(retry_after))),
            )
            raise AuthRateLimited(
                retry_after,
                "Too many failed sign-in attempts. Please try again later.",
            )


def record_login_failure(email: str) -> None:
    now = time.monotonic()
    key = _account_key(email)
    with _lock:
        state = _accounts.get(key)
        if state is None:
            _evict_if_full_locked(_accounts)
            state = _AccountState(window_started=now)
            _accounts[key] = state
        if (
            state.window_started == 0.0
            or now - state.window_started > AUTH_FAILURE_WINDOW_SECONDS
        ):
            state.failures = 0
            state.window_started = now
        state.failures += 1
        if state.failures >= AUTH_MAX_FAILED_LOGINS:
            state.lock_level += 1
            delay = min(
                AUTH_LOCKOUT_BASE_SECONDS * (2 ** (state.lock_level - 1)),
                AUTH_LOCKOUT_MAX_SECONDS,
            )
            state.locked_until = now + delay
            state.failures = 0
            state.window_started = now
            logger.warning(
                "Auth account lockout triggered account=%s lock_seconds=%s level=%s",
                key[:12],
                delay,
                state.lock_level,
            )


def record_login_success(email: str) -> None:
    key = _account_key(email)
    with _lock:
        _accounts.pop(key, None)


def begin_register_attempt(ip: str) -> None:
    now = time.monotonic()
    with _lock:
        _consume_ip_attempt_locked(
            "register", ip, AUTH_REGISTER_IP_LIMIT, AUTH_IP_WINDOW_SECONDS, now
        )
