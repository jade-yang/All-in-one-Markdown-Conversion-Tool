"""In-memory brute-force protection for authentication endpoints.

Tracks login/registration attempts per client IP and failed logins per
account. Account failures trigger bounded exponential lockouts that expire and
reset on a successful sign-in. The backend runs as a single uvicorn worker, so
an in-memory bounded store is sufficient; multi-worker deployments would need
a shared backend.
"""

from __future__ import annotations

import hashlib
import logging
import math
import threading
import time
from collections import OrderedDict, deque
from dataclasses import dataclass

from ..config import (
    AUTH_FAILURE_WINDOW_SECONDS,
    AUTH_IP_WINDOW_SECONDS,
    AUTH_LOCKOUT_BASE_SECONDS,
    AUTH_LOCKOUT_MAX_SECONDS,
    AUTH_LOGIN_IP_LIMIT,
    AUTH_MAX_FAILED_LOGINS,
    AUTH_MAX_TRACKED_KEYS,
    AUTH_REGISTER_IP_LIMIT,
)

logger = logging.getLogger(__name__)

_LOCKED_MESSAGE = "Too many failed sign-in attempts. Please try again later."
_CONCURRENT_MESSAGE = "Too many concurrent sign-in attempts. Please try again shortly."
_GENERIC_MESSAGE = "Too many authentication attempts. Please try again later."


class AuthRateLimited(Exception):
    def __init__(self, retry_after: float, message: str = _GENERIC_MESSAGE) -> None:
        super().__init__(message)
        self.retry_after = max(1, int(math.ceil(retry_after)))
        self.message = message


@dataclass
class LoginAttempt:
    """Reservation token for one admitted password verification."""

    key: str
    locked_probe: bool = False
    settled: bool = False


@dataclass
class _AccountState:
    failures: int = 0
    window_started: float = 0.0
    locked_until: float = 0.0
    lock_level: int = 0
    last_penalty_at: float = 0.0
    probe_used: bool = False
    in_flight: int = 0


_lock = threading.Lock()
_ip_attempts: "OrderedDict[tuple[str, str], deque[float]]" = OrderedDict()
_accounts: "OrderedDict[str, _AccountState]" = OrderedDict()


def _now() -> float:
    return time.monotonic()


def reset_auth_limits() -> None:
    """Clear all in-memory state (used by tests)."""
    with _lock:
        _ip_attempts.clear()
        _accounts.clear()


def _account_key(email: str) -> str:
    return hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()


def _evict_ip_attempts_locked(now: float) -> None:
    if len(_ip_attempts) < AUTH_MAX_TRACKED_KEYS:
        return
    cutoff = now - AUTH_IP_WINDOW_SECONDS
    for key in list(_ip_attempts.keys()):
        attempts = _ip_attempts[key]
        while attempts and attempts[0] <= cutoff:
            attempts.popleft()
        if not attempts:
            del _ip_attempts[key]
    while len(_ip_attempts) >= AUTH_MAX_TRACKED_KEYS:
        _ip_attempts.popitem(last=False)


def _consume_ip_attempt_locked(
    action: str, ip: str, limit: int, window: int, now: float
) -> None:
    key = (action, ip)
    attempts = _ip_attempts.get(key)
    if attempts is None:
        _evict_ip_attempts_locked(now)
        attempts = deque()
        _ip_attempts[key] = attempts
    else:
        _ip_attempts.move_to_end(key)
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


def _is_idle_locked(state: _AccountState, now: float) -> bool:
    return (
        state.in_flight == 0
        and state.locked_until <= now
        and (
            state.failures == 0
            or now - state.window_started > AUTH_FAILURE_WINDOW_SECONDS
        )
        and (
            state.lock_level == 0
            or state.last_penalty_at <= 0.0
            or now - state.last_penalty_at > AUTH_FAILURE_WINDOW_SECONDS
        )
    )


def _is_protected_locked(state: _AccountState, now: float) -> bool:
    return state.in_flight > 0 or state.locked_until > now or state.probe_used


def _prune_accounts_locked(now: float) -> None:
    if len(_accounts) < AUTH_MAX_TRACKED_KEYS:
        return
    for key in list(_accounts.keys()):
        if len(_accounts) < AUTH_MAX_TRACKED_KEYS:
            return
        if _is_idle_locked(_accounts[key], now):
            del _accounts[key]
    for key in list(_accounts.keys()):
        if len(_accounts) < AUTH_MAX_TRACKED_KEYS:
            return
        if not _is_protected_locked(_accounts[key], now):
            del _accounts[key]


def _get_or_create_account_locked(key: str, now: float) -> _AccountState:
    state = _accounts.get(key)
    if state is not None:
        _accounts.move_to_end(key)
        return state
    if len(_accounts) >= AUTH_MAX_TRACKED_KEYS:
        _prune_accounts_locked(now)
        if len(_accounts) >= AUTH_MAX_TRACKED_KEYS:
            # Store is saturated with active/protected accounts; never evict
            # them just because an attacker floods fresh account keys.
            logger.warning("Auth account store saturated; rejecting new account key")
            raise AuthRateLimited(1)
    state = _AccountState(window_started=now)
    _accounts[key] = state
    return state


def _decay_lock_level_locked(state: _AccountState, now: float) -> None:
    """Decay escalation after quiet failure windows so locks cannot pin forever."""
    if state.lock_level <= 0 or state.last_penalty_at <= 0.0:
        return
    periods = int((now - state.last_penalty_at) // AUTH_FAILURE_WINDOW_SECONDS)
    if periods <= 0:
        return
    state.lock_level = max(0, state.lock_level - periods)
    state.last_penalty_at += periods * AUTH_FAILURE_WINDOW_SECONDS
    if state.lock_level == 0:
        state.failures = 0
        state.window_started = now


def begin_login_attempt(ip: str, email: str) -> LoginAttempt:
    """Reserve one login verification slot for the IP and account."""
    now = _now()
    key = _account_key(email)
    with _lock:
        _consume_ip_attempt_locked(
            "login", ip, AUTH_LOGIN_IP_LIMIT, AUTH_IP_WINDOW_SECONDS, now
        )
        state = _accounts.get(key)
        if state is not None:
            _accounts.move_to_end(key)
            _decay_lock_level_locked(state, now)
            if state.locked_until and state.locked_until <= now:
                state.locked_until = 0.0
                state.probe_used = False
            if state.locked_until > now:
                retry_after = state.locked_until - now
                if state.in_flight > 0 or state.probe_used:
                    logger.warning(
                        "Auth login rejected while account locked account=%s "
                        "retry_after=%ss",
                        key[:12],
                        max(1, int(math.ceil(retry_after))),
                    )
                    raise AuthRateLimited(retry_after, _LOCKED_MESSAGE)
                # Allow a single verification probe per lock period so a
                # legitimate owner with the right password can recover; a
                # wrong probe stays throttled until the lock expires.
                state.probe_used = True
                state.in_flight += 1
                return LoginAttempt(key=key, locked_probe=True)
            failures = state.failures
            in_flight = state.in_flight
        else:
            failures = 0
            in_flight = 0

        if failures + in_flight >= AUTH_MAX_FAILED_LOGINS:
            logger.warning(
                "Auth login rejected at in-flight failure budget account=%s "
                "failures=%s in_flight=%s",
                key[:12],
                failures,
                in_flight,
            )
            if failures >= AUTH_MAX_FAILED_LOGINS:
                raise AuthRateLimited(AUTH_LOCKOUT_BASE_SECONDS, _LOCKED_MESSAGE)
            raise AuthRateLimited(1, _CONCURRENT_MESSAGE)

        if state is None:
            state = _get_or_create_account_locked(key, now)
        state.in_flight += 1
        return LoginAttempt(key=key)


def _settle_attempt_locked(attempt: LoginAttempt) -> _AccountState | None:
    if attempt.settled:
        return _accounts.get(attempt.key)
    attempt.settled = True
    state = _accounts.get(attempt.key)
    if state is not None:
        state.in_flight = max(0, state.in_flight - 1)
    return state


def record_login_failure(attempt: LoginAttempt) -> float | None:
    """Record a failed verification.

    Returns the remaining lock time when the account is (or just became)
    locked, so the caller answers with 429 + Retry-After. Returns None for a
    normal failure that should answer 401.
    """
    now = _now()
    with _lock:
        if attempt.settled:
            return None
        state = _settle_attempt_locked(attempt)
        if state is None:
            try:
                state = _get_or_create_account_locked(attempt.key, now)
            except AuthRateLimited:
                return 1.0
        else:
            _accounts.move_to_end(attempt.key)
        _decay_lock_level_locked(state, now)
        if state.locked_until > now:
            # A concurrent failure (or failed probe) must not extend the lock.
            return state.locked_until - now
        if state.locked_until:
            state.locked_until = 0.0
            state.probe_used = False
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
            state.last_penalty_at = now
            state.probe_used = False
            state.failures = 0
            state.window_started = now
            logger.warning(
                "Auth account lockout triggered account=%s lock_seconds=%s level=%s",
                attempt.key[:12],
                delay,
                state.lock_level,
            )
            return delay
        return None


def record_login_success(attempt: LoginAttempt) -> None:
    now = _now()
    with _lock:
        if attempt.settled:
            return
        state = _settle_attempt_locked(attempt)
        if state is None:
            return
        state.failures = 0
        state.window_started = now
        state.locked_until = 0.0
        state.lock_level = 0
        state.last_penalty_at = 0.0
        state.probe_used = False
        if state.in_flight == 0:
            _accounts.pop(attempt.key, None)


def abandon_login_attempt(attempt: LoginAttempt) -> None:
    """Release an unsettled reservation after an error or cancellation."""
    now = _now()
    with _lock:
        if attempt.settled:
            return
        attempt.settled = True
        state = _accounts.get(attempt.key)
        if state is None:
            return
        state.in_flight = max(0, state.in_flight - 1)
        if attempt.locked_probe and state.locked_until > now:
            state.probe_used = False
        if (
            state.in_flight == 0
            and state.failures == 0
            and state.locked_until <= now
            and state.lock_level == 0
        ):
            _accounts.pop(attempt.key, None)


def begin_register_attempt(ip: str) -> None:
    now = _now()
    with _lock:
        _consume_ip_attempt_locked(
            "register", ip, AUTH_REGISTER_IP_LIMIT, AUTH_IP_WINDOW_SECONDS, now
        )
