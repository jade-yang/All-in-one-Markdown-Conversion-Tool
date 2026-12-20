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
from collections import OrderedDict, deque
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

# IP attempt windows and account lockout state evolve independently; keeping
# separate bounded LRU stores stops a flood of one key type from evicting the
# other type's counters.
_MAX_TRACKED_IP_KEYS = 10_000
_MAX_TRACKED_ACCOUNT_KEYS = 10_000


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
    last_penalty_at: float = 0.0
    locked_probe_used: bool = False
    in_flight: int = 0


def _now() -> float:
    return time.monotonic()


@dataclass
class LoginAttempt:
    """Reservation token for one admitted password verification."""

    key: str
    locked_probe: bool = False
    settled: bool = False


_lock = threading.Lock()
_ip_attempts: "OrderedDict[tuple[str, str], deque[float]]" = OrderedDict()
_accounts: "OrderedDict[str, _AccountState]" = OrderedDict()


def reset_auth_limits() -> None:
    """Clear all in-memory state (used by tests)."""
    with _lock:
        _ip_attempts.clear()
        _accounts.clear()


def _account_key(email: str) -> str:
    return hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()


def _evict_ip_attempts_if_full_locked(now: float) -> None:
    if len(_ip_attempts) < _MAX_TRACKED_IP_KEYS:
        return
    cutoff = now - AUTH_IP_WINDOW_SECONDS
    for key in list(_ip_attempts.keys()):
        attempts = _ip_attempts[key]
        while attempts and attempts[0] <= cutoff:
            attempts.popleft()
        if not attempts:
            del _ip_attempts[key]
    while len(_ip_attempts) >= _MAX_TRACKED_IP_KEYS:
        _ip_attempts.popitem(last=False)


def _account_is_hard_protected_locked(state: _AccountState, now: float) -> bool:
    return (
        state.in_flight > 0
        or state.locked_until > now
        or state.locked_probe_used
    )


def _evict_accounts_if_full_locked(now: float) -> None:
    if len(_accounts) < _MAX_TRACKED_ACCOUNT_KEYS:
        return
    # First discard idle/expired account state.
    for key in list(_accounts.keys()):
        if len(_accounts) < _MAX_TRACKED_ACCOUNT_KEYS:
            return
        state = _accounts[key]
        if (
            state.in_flight == 0
            and state.locked_until <= now
            and (state.failures == 0 or now - state.window_started > AUTH_FAILURE_WINDOW_SECONDS)
            and (
                state.lock_level == 0
                or state.last_penalty_at <= 0.0
                or now - state.last_penalty_at > AUTH_FAILURE_WINDOW_SECONDS
            )
        ):
            del _accounts[key]
    # Then evict least-recently-used unlocked accounts, preserving active
    # lockouts and in-flight reservations so flooding new keys cannot clear
    # another account's protection state.
    for key in list(_accounts.keys()):
        if len(_accounts) < _MAX_TRACKED_ACCOUNT_KEYS:
            return
        if not _account_is_hard_protected_locked(_accounts[key], now):
            del _accounts[key]
    # Extremely unlikely: every tracked account is locked/in-flight. Keep the
    # store bounded, preferring to preserve the newest entries.
    while len(_accounts) >= _MAX_TRACKED_ACCOUNT_KEYS:
        evicted_key, _ = _accounts.popitem(last=False)
        logger.warning(
            "Auth account store saturated; evicting protected account key=%s",
            evicted_key[:12],
        )


def _get_or_create_account_locked(key: str, now: float) -> _AccountState:
    state = _accounts.get(key)
    if state is not None:
        _accounts.move_to_end(key)
        return state
    _evict_accounts_if_full_locked(now)
    state = _AccountState(window_started=now)
    _accounts[key] = state
    return state


def _decay_lock_level_locked(state: _AccountState, now: float) -> None:
    """Decay escalation one level per quiet failure window.

    Repeated failures keep ``last_penalty_at`` fresh so active attacks still
    escalate, but an account that is left alone returns to the base lockout
    instead of staying pinned at the maximum delay forever.
    """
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


def _consume_ip_attempt_locked(
    action: str, ip: str, limit: int, window: int, now: float
) -> None:
    key = (action, ip)
    attempts = _ip_attempts.get(key)
    if attempts is None:
        _evict_ip_attempts_if_full_locked(now)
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


def begin_login_attempt(ip: str, email: str) -> LoginAttempt:
    """Reserve one login verification slot for the IP and account.

    The reservation participates in the failure budget so a burst of
    concurrent requests cannot all pass the lock check before any failure is
    recorded. Callers must settle the returned token with
    ``record_login_success`` / ``record_login_failure``; ``abandon_login_attempt``
    releases it if password verification is interrupted.
    """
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
                state.locked_probe_used = False
        if state and state.locked_until > now:
            retry_after = state.locked_until - now
            if state.in_flight > 0 or state.locked_probe_used:
                logger.warning(
                    "Auth login rejected while account locked account=%s "
                    "retry_after=%ss",
                    key[:12],
                    max(1, int(math.ceil(retry_after))),
                )
                raise AuthRateLimited(
                    retry_after,
                    "Too many failed sign-in attempts. Please try again later.",
                )
            # A single verification probe per lock period lets a legitimate
            # owner with the correct password recover immediately; a wrong
            # probe is throttled until the remaining lock seconds elapse.
            state.locked_probe_used = True
            state.in_flight += 1
            logger.warning(
                "Auth login probe allowed while account locked account=%s "
                "retry_after=%ss",
                key[:12],
                max(1, int(math.ceil(retry_after))),
            )
            return LoginAttempt(key=key, locked_probe=True)
        failures = state.failures if state is not None else 0
        in_flight = state.in_flight if state is not None else 0
        if failures + in_flight >= AUTH_MAX_FAILED_LOGINS:
            logger.warning(
                "Auth login rejected at in-flight failure budget account=%s "
                "failures=%s in_flight=%s",
                key[:12],
                failures,
                in_flight,
            )
            raise AuthRateLimited(
                1,
                "Too many concurrent sign-in attempts. Please try again shortly.",
            )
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
    """Record a failed verification; return remaining lock time if already locked.

    A request admitted before a concurrent failure triggered the lock must not
    extend or escalate it. Returning the remaining lock lets the caller answer
    with 429 after the await instead of silently counting another attempt.
    """
    now = _now()
    with _lock:
        if attempt.settled:
            return None
        state = _settle_attempt_locked(attempt)
        if state is None:
            state = _get_or_create_account_locked(attempt.key, now)
        else:
            _accounts.move_to_end(attempt.key)
        _decay_lock_level_locked(state, now)
        if state.locked_until > now:
            logger.warning(
                "Auth login failed while account locked account=%s retry_after=%ss",
                attempt.key[:12],
                max(1, int(math.ceil(state.locked_until - now))),
            )
            return state.locked_until - now
        if state.locked_until:
            state.locked_until = 0.0
            state.locked_probe_used = False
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
            state.locked_probe_used = False
            state.failures = 0
            state.window_started = now
            logger.warning(
                "Auth account lockout triggered account=%s lock_seconds=%s level=%s",
                attempt.key[:12],
                delay,
                state.lock_level,
            )
        return None


def record_login_success(attempt: LoginAttempt) -> None:
    now = _now()
    with _lock:
        if attempt.settled:
            return
        state = _settle_attempt_locked(attempt)
        if state is None:
            return
        was_locked = state.locked_until > now
        if state.in_flight > 0:
            # Another admitted attempt is still verifying; clear the account's
            # failure/lock state but keep the reservation count intact.
            state.failures = 0
            state.window_started = now
            state.locked_until = 0.0
            state.lock_level = 0
            state.last_penalty_at = 0.0
            state.locked_probe_used = False
        else:
            _accounts.pop(attempt.key, None)
        if was_locked:
            logger.warning(
                "Auth account lock cleared by successful login account=%s probe=%s",
                attempt.key[:12],
                attempt.locked_probe,
            )


def abandon_login_attempt(attempt: LoginAttempt) -> None:
    """Release an unsettled reservation after an unexpected error/cancellation."""
    with _lock:
        if attempt.settled:
            return
        state = _settle_attempt_locked(attempt)
        if state is None:
            return
        if attempt.locked_probe and state.locked_until > _now():
            # Do not burn the owner's probe if verification was interrupted.
            state.locked_probe_used = False
        if state.in_flight == 0:
            if (
                state.failures == 0
                and state.locked_until <= _now()
                and state.lock_level == 0
            ):
                _accounts.pop(attempt.key, None)


def begin_register_attempt(ip: str) -> None:
    now = _now()
    with _lock:
        _consume_ip_attempt_locked(
            "register", ip, AUTH_REGISTER_IP_LIMIT, AUTH_IP_WINDOW_SECONDS, now
        )
