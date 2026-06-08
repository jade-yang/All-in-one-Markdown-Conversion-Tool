"""
IP-based rate limiter for file conversions
"""

import sqlite3
import datetime as _dt
from pathlib import Path
from ..config import STORAGE_DIR

BATCH_LIMIT = 3
FIVE_HOUR_LIMIT = 30
DAILY_LIMIT = 90


def get_rate_db() -> sqlite3.Connection:
    db_path = STORAGE_DIR / "db" / "rate_limit.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_rate_db():
    conn = get_rate_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS rate_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ip TEXT NOT NULL,
            endpoint TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_rate_ip_time ON rate_log(ip, created_at)
    """)
    conn.commit()
    conn.close()


def _now() -> str:
    return _dt.datetime.now(_dt.UTC).isoformat()


def record_conversion(ip: str):
    conn = get_rate_db()
    conn.execute(
        "INSERT INTO rate_log (ip, endpoint, created_at) VALUES (?, ?, ?)",
        (ip, "convert/file", _now()),
    )
    conn.commit()
    conn.close()


def check_rate_limit(ip: str, batch_count: int = 1) -> tuple[bool, str]:
    """
    Returns (allowed, reason).
    Checks: batch limit, 5-hour window, daily window.
    """
    conn = get_rate_db()

    today = _dt.datetime.now(_dt.UTC).strftime("%Y-%m-%d")
    five_hours_ago = (
        _dt.datetime.now(_dt.UTC) - _dt.timedelta(hours=5)
    ).isoformat()

    # Daily count
    daily = conn.execute(
        "SELECT COUNT(*) FROM rate_log WHERE ip = ? AND created_at LIKE ?",
        (ip, f"{today}%"),
    ).fetchone()[0]

    if daily + batch_count > DAILY_LIMIT:
        conn.close()
        return False, f"已超过每日转换上限（{DAILY_LIMIT} 个文件）"

    # 5-hour count
    five_hour = conn.execute(
        "SELECT COUNT(*) FROM rate_log WHERE ip = ? AND created_at >= ?",
        (ip, five_hours_ago),
    ).fetchone()[0]

    if five_hour + batch_count > FIVE_HOUR_LIMIT:
        conn.close()
        return False, f"已超过 5 小时转换上限（{FIVE_HOUR_LIMIT} 个文件）"

    conn.close()
    return True, ""


def get_ip_limits(ip: str) -> dict:
    """Get current usage stats for the given IP."""
    conn = get_rate_db()

    today = _dt.datetime.now(_dt.UTC).strftime("%Y-%m-%d")
    five_hours_ago = (
        _dt.datetime.now(_dt.UTC) - _dt.timedelta(hours=5)
    ).isoformat()

    daily = conn.execute(
        "SELECT COUNT(*) FROM rate_log WHERE ip = ? AND created_at LIKE ?",
        (ip, f"{today}%"),
    ).fetchone()[0]

    five_hour = conn.execute(
        "SELECT COUNT(*) FROM rate_log WHERE ip = ? AND created_at >= ?",
        (ip, five_hours_ago),
    ).fetchone()[0]

    conn.close()

    return {
        "used_today": daily,
        "daily_limit": DAILY_LIMIT,
        "used_5h": five_hour,
        "five_hour_limit": FIVE_HOUR_LIMIT,
        "batch_limit": BATCH_LIMIT,
    }
