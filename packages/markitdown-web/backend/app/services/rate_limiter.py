"""
Per-IP and per-user conversion rate limiter.

Quota is enforced on two independent dimensions so that a single account or a
shared NAT address cannot exhaust the site-wide allowance for everyone else.
"""

import datetime as _dt
import sqlite3
from pathlib import Path

from ..config import RATE_LOG_MAX_ROWS, RATE_LOG_RETENTION_DAYS, STORAGE_DIR
from ..storage_security import harden_existing_private_file, harden_private_file

BATCH_LIMIT = 3
FIVE_HOUR_LIMIT = 30
DAILY_LIMIT = 90
SUBJECT_FIVE_HOUR_LIMIT = 30
SUBJECT_DAILY_LIMIT = 90


def get_rate_db() -> sqlite3.Connection:
    db_path = STORAGE_DIR / "db" / "rate_limit.db"
    harden_private_file(db_path)
    conn = sqlite3.connect(str(db_path), timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA trusted_schema=OFF")
    conn.execute("PRAGMA secure_delete=ON")
    harden_existing_private_file(Path(str(db_path) + "-wal"))
    harden_existing_private_file(Path(str(db_path) + "-shm"))
    return conn


def init_rate_db() -> None:
    conn = get_rate_db()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS rate_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ip TEXT NOT NULL,
                subject TEXT NOT NULL DEFAULT '',
                endpoint TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(rate_log)").fetchall()
        }
        if "subject" not in columns:
            conn.execute(
                "ALTER TABLE rate_log ADD COLUMN subject TEXT NOT NULL DEFAULT ''"
            )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_rate_ip_time ON rate_log(ip, created_at)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_rate_subject_time "
            "ON rate_log(subject, created_at)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_rate_created_at ON rate_log(created_at)"
        )
        _cleanup_rate_logs(conn)
        conn.commit()
    finally:
        conn.close()


def _cleanup_rate_logs(conn: sqlite3.Connection) -> int:
    cutoff = (
        _dt.datetime.now(_dt.UTC) - _dt.timedelta(days=RATE_LOG_RETENTION_DAYS)
    ).isoformat()
    cursor = conn.execute("DELETE FROM rate_log WHERE created_at < ?", (cutoff,))
    deleted = max(cursor.rowcount, 0)
    conn.execute(
        "DELETE FROM rate_log WHERE id NOT IN "
        "(SELECT id FROM rate_log ORDER BY id DESC LIMIT ?)",
        (RATE_LOG_MAX_ROWS,),
    )
    return deleted


def cleanup_rate_logs() -> int:
    """Apply retention and a hard row cap to the rate-limit table."""
    conn = get_rate_db()
    try:
        deleted = _cleanup_rate_logs(conn)
        conn.commit()
        return deleted
    finally:
        conn.close()


def _now() -> str:
    return _dt.datetime.now(_dt.UTC).isoformat()


def _usage(
    conn: sqlite3.Connection, *, ip: str | None = None, subject: str | None = None
) -> tuple[int, int]:
    clauses: list[str] = []
    params: list[str] = []
    if ip is not None:
        clauses.append("ip = ?")
        params.append(ip)
    if subject is not None:
        clauses.append("subject = ?")
        params.append(subject)
    if not clauses:
        raise ValueError("ip or subject is required")
    where = " AND ".join(clauses)
    now = _dt.datetime.now(_dt.UTC)
    today = now.strftime("%Y-%m-%d")
    five_hours_ago = (now - _dt.timedelta(hours=5)).isoformat()
    daily = conn.execute(
        f"SELECT COUNT(*) FROM rate_log WHERE {where} AND created_at LIKE ?",
        (*params, f"{today}%"),
    ).fetchone()[0]
    five_hour = conn.execute(
        f"SELECT COUNT(*) FROM rate_log WHERE {where} AND created_at >= ?",
        (*params, five_hours_ago),
    ).fetchone()[0]
    return daily, five_hour


def reserve_conversion(
    ip: str, endpoint: str = "convert/file", *, subject: str = ""
) -> tuple[bool, str]:
    """Atomically check and consume IP and account quota, preventing races."""
    conn = get_rate_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        daily, five_hour = _usage(conn, ip=ip)
        if daily + 1 > DAILY_LIMIT:
            conn.rollback()
            return False, f"已超过每日转换上限（{DAILY_LIMIT} 个文件）"
        if five_hour + 1 > FIVE_HOUR_LIMIT:
            conn.rollback()
            return False, f"已超过 5 小时转换上限（{FIVE_HOUR_LIMIT} 个文件）"
        if subject:
            subject_daily, subject_five_hour = _usage(conn, subject=subject)
            if subject_daily + 1 > SUBJECT_DAILY_LIMIT:
                conn.rollback()
                return (
                    False,
                    f"已超过当前账号每日转换上限（{SUBJECT_DAILY_LIMIT} 个文件）",
                )
            if subject_five_hour + 1 > SUBJECT_FIVE_HOUR_LIMIT:
                conn.rollback()
                return (
                    False,
                    f"已超过当前账号 5 小时转换上限（{SUBJECT_FIVE_HOUR_LIMIT} 个文件）",
                )
        conn.execute(
            "INSERT INTO rate_log (ip, subject, endpoint, created_at) "
            "VALUES (?, ?, ?, ?)",
            (ip, subject, endpoint, _now()),
        )
        conn.commit()
        return True, ""
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def check_rate_limit(
    ip: str, batch_count: int = 1, *, subject: str = ""
) -> tuple[bool, str]:
    conn = get_rate_db()
    try:
        daily, five_hour = _usage(conn, ip=ip)
        subject_daily, subject_five_hour = (
            _usage(conn, subject=subject) if subject else (0, 0)
        )
    finally:
        conn.close()
    if daily + batch_count > DAILY_LIMIT:
        return False, f"已超过每日转换上限（{DAILY_LIMIT} 个文件）"
    if five_hour + batch_count > FIVE_HOUR_LIMIT:
        return False, f"已超过 5 小时转换上限（{FIVE_HOUR_LIMIT} 个文件）"
    if subject:
        if subject_daily + batch_count > SUBJECT_DAILY_LIMIT:
            return (
                False,
                f"已超过当前账号每日转换上限（{SUBJECT_DAILY_LIMIT} 个文件）",
            )
        if subject_five_hour + batch_count > SUBJECT_FIVE_HOUR_LIMIT:
            return (
                False,
                f"已超过当前账号 5 小时转换上限（{SUBJECT_FIVE_HOUR_LIMIT} 个文件）",
            )
    return True, ""


def get_ip_limits(ip: str, *, subject: str = "") -> dict:
    conn = get_rate_db()
    try:
        daily, five_hour = _usage(conn, ip=ip)
        subject_daily, subject_five_hour = (
            _usage(conn, subject=subject) if subject else (0, 0)
        )
    finally:
        conn.close()
    payload = {
        "used_today": daily,
        "daily_limit": DAILY_LIMIT,
        "used_5h": five_hour,
        "five_hour_limit": FIVE_HOUR_LIMIT,
        "batch_limit": BATCH_LIMIT,
    }
    if subject:
        payload.update(
            {
                "subject_used_today": subject_daily,
                "subject_daily_limit": SUBJECT_DAILY_LIMIT,
                "subject_used_5h": subject_five_hour,
                "subject_five_hour_limit": SUBJECT_FIVE_HOUR_LIMIT,
            }
        )
    return payload
