"""Tenant-scoped conversion quota backed by the shared conversions table.

Quota is owned by the authenticated tenant (the same key used by dashboard
and history), never by a client IP that can be shared behind NAT/proxies or
spoofed through forwarding headers. Counting and reservation happen in one
SQLite ``BEGIN IMMEDIATE`` transaction so concurrent submissions are
serialized and cannot both slip past the limit.
"""

from __future__ import annotations

import datetime as _dt
import math

from ..db import database as db

BATCH_LIMIT = 3
FIVE_HOUR_LIMIT = 30
DAILY_LIMIT = 90
FIVE_HOUR_WINDOW = _dt.timedelta(hours=5)


class QuotaReservation(tuple):
    """Two-tuple ``(allowed, reason)`` carrying the optional Retry-After."""

    def __new__(cls, allowed: bool, reason: str, retry_after: int | None = None):
        instance = super().__new__(cls, (allowed, reason))
        instance.retry_after = retry_after
        return instance


def _now() -> _dt.datetime:
    return _dt.datetime.now(_dt.UTC)


def _format_utc(value: _dt.datetime | None) -> str | None:
    if value is None:
        return None
    value = value.astimezone(_dt.UTC)
    if value.microsecond:
        # Round up to the next whole second so "after X" is never early.
        value = value.replace(microsecond=0) + _dt.timedelta(seconds=1)
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def _reset_times(usage: dict) -> tuple[_dt.datetime, _dt.datetime]:
    daily_reset = usage["next_day"]
    oldest = usage["oldest_5h"]
    five_reset = oldest + FIVE_HOUR_WINDOW if oldest else usage["now"]
    return daily_reset, five_reset


def _daily_exceeded_message(usage: dict) -> str:
    daily_reset, _ = _reset_times(usage)
    return (
        f"已超过当前账号每日转换上限（{DAILY_LIMIT} 个文件），"
        f"请在 {_format_utc(daily_reset)} 后重试"
    )


def _five_hour_exceeded_message(usage: dict) -> str:
    _, five_reset = _reset_times(usage)
    return (
        f"已超过当前账号 5 小时转换上限（{FIVE_HOUR_LIMIT} 个文件），"
        f"请在 {_format_utc(five_reset)} 后重试"
    )


def _violation_with_reset(usage: dict) -> tuple[str | None, _dt.datetime | None]:
    """Return the 429 detail and the reset time it refers to."""
    daily_exceeded = usage["used_today"] + 1 > DAILY_LIMIT
    five_exceeded = usage["used_5h"] + 1 > FIVE_HOUR_LIMIT
    if not daily_exceeded and not five_exceeded:
        return None, None
    daily_reset, five_reset = _reset_times(usage)
    if daily_exceeded and five_exceeded:
        # Both windows must clear before the next request can succeed.
        if five_reset > daily_reset:
            return _five_hour_exceeded_message(usage), five_reset
        return _daily_exceeded_message(usage), daily_reset
    if daily_exceeded:
        return _daily_exceeded_message(usage), daily_reset
    return _five_hour_exceeded_message(usage), five_reset


def _violation(usage: dict) -> str | None:
    return _violation_with_reset(usage)[0]


def _retry_after_seconds(reset_at: _dt.datetime | None, now: _dt.datetime) -> int:
    if reset_at is None:
        return 1
    return max(1, int(math.ceil((reset_at - now).total_seconds())))


def reserve_conversion(
    tenant_id: str,
    *,
    task_id: str,
    created_by: str,
    client_ip: str = "",
    filename: str | None = None,
    source_url: str | None = None,
    file_size: int | None = None,
    detected_format: str | None = None,
    now: _dt.datetime | None = None,
) -> tuple[bool, str]:
    """Atomically check tenant quota and persist the processing task row.

    The conversion worker later updates this same row (preserving
    ``created_at``), so the quota ledger and the task lifecycle share one
    source of truth.
    """
    conn = db.get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        current = now or _now()
        usage = db.compute_quota_usage(conn, tenant_id, current)
        reason, reset_at = _violation_with_reset(usage)
        if reason:
            conn.rollback()
            return QuotaReservation(
                False, reason, _retry_after_seconds(reset_at, current)
            )
        conn.execute(
            "INSERT INTO conversions "
            "(task_id, tenant_id, created_by, client_ip, status, filename, "
            "source_url, file_size, detected_format, created_at) "
            "VALUES (?, ?, ?, ?, 'processing', ?, ?, ?, ?, ?)",
            (
                task_id,
                tenant_id,
                created_by,
                client_ip,
                filename,
                source_url,
                file_size,
                detected_format,
                current.isoformat(),
            ),
        )
        conn.commit()
        return QuotaReservation(True, "", None)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_tenant_limits(
    tenant_id: str, now: _dt.datetime | None = None
) -> dict:
    """Return current tenant quota usage and the next reset instants."""
    current = now or _now()
    conn = db.get_db()
    try:
        usage = db.compute_quota_usage(conn, tenant_id, current)
    finally:
        conn.close()
    daily_reset, five_reset = _reset_times(usage)
    return {
        "used_today": usage["used_today"],
        "daily_limit": DAILY_LIMIT,
        "used_5h": usage["used_5h"],
        "five_hour_limit": FIVE_HOUR_LIMIT,
        "batch_limit": BATCH_LIMIT,
        "daily_reset_at": _format_utc(daily_reset),
        "five_hour_reset_at": _format_utc(five_reset),
    }
