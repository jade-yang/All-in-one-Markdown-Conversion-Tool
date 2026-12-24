"""Per-tenant submission rate limiting for conversion endpoints.

Every attempt to ``/api/v1/convert/file`` or ``/api/v1/convert/url`` is
counted, including validation failures and conversions that later fail. This
is deliberately independent from the successful-conversion quota: failed or
stale tasks still do not consume the normal 30/5h or 90/day quota, but a
tenant cannot flood the API/worker with unbounded invalid or guaranteed-fail
submissions.

State is an in-memory bounded LRU of sliding windows. It runs as a single
uvicorn worker today; multi-worker deployments would need a shared store.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from collections import OrderedDict, deque

from ..config import (
    CONVERT_SUBMIT_MAX_TRACKED_TENANTS,
    CONVERT_SUBMIT_PER_HOUR,
    CONVERT_SUBMIT_PER_MINUTE,
)

logger = logging.getLogger(__name__)

_MINUTE_WINDOW_SECONDS = 60.0
_HOUR_WINDOW_SECONDS = 3600.0
_MESSAGE = "提交过于频繁，请稍后再试"


class SubmissionRateLimited(Exception):
    def __init__(self, retry_after: float, message: str = _MESSAGE) -> None:
        super().__init__(message)
        self.retry_after = max(1, int(math.ceil(retry_after)))
        self.message = message


_lock = threading.Lock()
_attempts: "OrderedDict[str, deque[float]]" = OrderedDict()


def _now() -> float:
    return time.monotonic()


def reset_submission_limits() -> None:
    """Clear all in-memory state (used by tests)."""
    with _lock:
        _attempts.clear()


def _prune_locked(attempts: deque[float], cutoff: float) -> None:
    while attempts and attempts[0] <= cutoff:
        attempts.popleft()


def _evict_locked(now: float) -> None:
    if len(_attempts) < CONVERT_SUBMIT_MAX_TRACKED_TENANTS:
        return
    hour_cutoff = now - _HOUR_WINDOW_SECONDS
    for key in list(_attempts.keys()):
        if len(_attempts) < CONVERT_SUBMIT_MAX_TRACKED_TENANTS:
            return
        attempts = _attempts[key]
        _prune_locked(attempts, hour_cutoff)
        if not attempts:
            del _attempts[key]
    # If active tenants still fill the map, drop the least recently seen
    # window. This bounds memory under tenant-key churn; the evicted tenant
    # simply gets a fresh window on its next submission.
    while len(_attempts) >= CONVERT_SUBMIT_MAX_TRACKED_TENANTS:
        _attempts.popitem(last=False)


def consume_submission(tenant_id: str, *, now: float | None = None) -> None:
    """Count one submission attempt or raise SubmissionRateLimited."""
    current = _now() if now is None else now
    with _lock:
        attempts = _attempts.get(tenant_id)
        if attempts is None:
            _evict_locked(current)
            attempts = deque()
            _attempts[tenant_id] = attempts
        else:
            _attempts.move_to_end(tenant_id)

        _prune_locked(attempts, current - _HOUR_WINDOW_SECONDS)

        minute_cutoff = current - _MINUTE_WINDOW_SECONDS
        minute_count = 0
        oldest_minute: float | None = None
        for timestamp in attempts:
            if timestamp > minute_cutoff:
                minute_count += 1
                if oldest_minute is None:
                    oldest_minute = timestamp

        waits: list[float] = []
        if minute_count >= CONVERT_SUBMIT_PER_MINUTE and oldest_minute is not None:
            waits.append(oldest_minute + _MINUTE_WINDOW_SECONDS - current)
        if len(attempts) >= CONVERT_SUBMIT_PER_HOUR and attempts:
            waits.append(attempts[0] + _HOUR_WINDOW_SECONDS - current)
        if waits:
            exc = SubmissionRateLimited(max(waits))
            logger.warning(
                "Conversion submission rate limit exceeded tenant=%s retry_after=%ss",
                tenant_id[:12],
                exc.retry_after,
            )
            raise exc
        attempts.append(current)
