"""
Database layer — SQLite for conversion history (tenant-isolated)
"""

import datetime as _dt
import sqlite3
from pathlib import Path

from ..config import (
    CONVERSION_TIMEOUT_SECONDS,
    DATABASE_PATH,
    RESULT_PREVIEW_LIMIT,
    STALE_TASK_HOURS,
)
from ..storage_security import harden_existing_private_file, harden_private_file


def _parse_utc(value) -> _dt.datetime | None:
    if isinstance(value, _dt.datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = _dt.datetime.fromisoformat(value)
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_dt.UTC)
    return parsed.astimezone(_dt.UTC)


def compute_quota_usage(
    conn: sqlite3.Connection,
    tenant_id: str,
    now: _dt.datetime | None = None,
    *,
    include_deleted: bool = True,
) -> dict:
    """Count quota-occupying conversions for one tenant from the shared table.

    Only successful conversions and non-stale in-flight processing rows
    occupy quota. Failed tasks and processing rows older than the stale-task
    grace period (which cleanup is about to fail) are excluded so they cannot
    lock a tenant out. Soft-deleted rows remain counted by default so deleting
    history cannot reset quota; user-visible dashboard stats pass
    include_deleted=False instead.
    """
    now = now or _dt.datetime.now(_dt.UTC)
    if now.tzinfo is None:
        now = now.replace(tzinfo=_dt.UTC)
    now = now.astimezone(_dt.UTC)
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    next_day = day_start + _dt.timedelta(days=1)
    five_start = now - _dt.timedelta(hours=5)
    grace_hours = max(STALE_TASK_HOURS, CONVERSION_TIMEOUT_SECONDS / 3600.0)
    stale_cutoff = now - _dt.timedelta(hours=grace_hours)
    query_start = min(day_start, five_start)
    deleted_clause = "" if include_deleted else "AND deleted_at IS NULL "
    rows = conn.execute(
        "SELECT created_at FROM conversions "
        "WHERE tenant_id=? "
        "AND (status='completed' OR (status='processing' AND created_at>=?)) "
        f"{deleted_clause}"
        "AND created_at>=?",
        (tenant_id, stale_cutoff.isoformat(), query_start.isoformat()),
    ).fetchall()
    used_today = 0
    used_5h = 0
    oldest_5h = None
    for row in rows:
        created = _parse_utc(row["created_at"])
        if created is None:
            continue
        if day_start <= created < next_day:
            used_today += 1
        if created >= five_start:
            used_5h += 1
            if oldest_5h is None or created < oldest_5h:
                oldest_5h = created
    return {
        "used_today": used_today,
        "used_5h": used_5h,
        "oldest_5h": oldest_5h,
        "day_start": day_start,
        "next_day": next_day,
        "five_start": five_start,
        "now": now,
    }


def _now() -> str:
    return _dt.datetime.now(_dt.UTC).isoformat()


def get_db() -> sqlite3.Connection:
    db_path = Path(DATABASE_PATH)
    harden_private_file(db_path)
    conn = sqlite3.connect(str(db_path), timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA trusted_schema=OFF")
    conn.execute("PRAGMA secure_delete=ON")
    harden_existing_private_file(Path(str(db_path) + "-wal"))
    harden_existing_private_file(Path(str(db_path) + "-shm"))
    return conn


def init_db():
    conn = get_db()
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS conversions (
            task_id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL DEFAULT '',
            tenant_id TEXT NOT NULL DEFAULT '',
            created_by TEXT,
            client_ip TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'processing',
            filename TEXT,
            source_url TEXT,
            file_size INTEGER,
            detected_format TEXT,
            markdown_preview TEXT,
            markdown_full TEXT,
            markdown_length INTEGER,
            error_message TEXT,
            created_at TEXT NOT NULL,
            completed_at TEXT,
            deleted_at TEXT
        )
        """
    )
    columns = {row[1] for row in conn.execute("PRAGMA table_info(conversions)")}
    if "owner_id" not in columns:
        # Legacy rows have no trustworthy owner and intentionally remain
        # inaccessible rather than being reassigned based on spoofable IPs.
        conn.execute(
            "ALTER TABLE conversions ADD COLUMN owner_id TEXT NOT NULL DEFAULT ''"
        )
    if "tenant_id" not in columns:
        conn.execute(
            "ALTER TABLE conversions ADD COLUMN tenant_id TEXT NOT NULL DEFAULT ''"
        )
    if "created_by" not in columns:
        conn.execute("ALTER TABLE conversions ADD COLUMN created_by TEXT")
    for column, ddl in (
        ("error_code", "TEXT"),
        ("error_stage", "TEXT"),
        ("http_status", "INTEGER"),
        ("duration_ms", "INTEGER"),
        ("page_title", "TEXT"),
        ("deleted_at", "TEXT"),
    ):
        if column not in columns:
            conn.execute(f"ALTER TABLE conversions ADD COLUMN {column} {ddl}")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_owner_id ON conversions(owner_id)")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_tenant_created "
        "ON conversions(tenant_id, created_at DESC)"
    )
    conn.commit()
    conn.close()

    from .auth import init_auth_db

    init_auth_db()


def save_task(
    task_id,
    tenant_id,
    created_by,
    client_ip,
    status,
    filename=None,
    source_url=None,
    file_size=None,
    detected_format=None,
    error_message=None,
):
    conn = get_db()
    conn.execute(
        "INSERT INTO conversions "
        "(task_id, tenant_id, created_by, client_ip, status, filename, source_url, file_size, "
        "detected_format, error_message, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(task_id) DO UPDATE SET "
        "tenant_id=excluded.tenant_id, created_by=excluded.created_by, "
        "client_ip=excluded.client_ip, status=excluded.status, "
        "filename=COALESCE(excluded.filename, conversions.filename), "
        "source_url=COALESCE(excluded.source_url, conversions.source_url), "
        "file_size=COALESCE(excluded.file_size, conversions.file_size), "
        "detected_format=COALESCE(excluded.detected_format, conversions.detected_format), "
        "error_message=excluded.error_message",
        (
            task_id,
            tenant_id,
            created_by,
            client_ip,
            status,
            filename,
            source_url,
            file_size,
            detected_format,
            error_message,
            _now(),
        ),
    )
    conn.commit()
    conn.close()


def update_task_result(
    task_id,
    status,
    markdown_text,
    markdown_length,
    error_message=None,
    *,
    error_code=None,
    error_stage=None,
    http_status=None,
    duration_ms=None,
    page_title=None,
):
    # Persist only a bounded preview. The full Markdown text is already saved
    # to the results directory and served from disk; storing it here would bloat
    # the database and make every completed task's write path O(megabytes).
    preview = (markdown_text or "")[:RESULT_PREVIEW_LIMIT] or None
    conn = get_db()
    conn.execute(
        "UPDATE conversions SET status=?, markdown_preview=?, markdown_full=?, "
        "markdown_length=?, error_message=?, error_code=?, error_stage=?, "
        "http_status=?, duration_ms=COALESCE(?, duration_ms), "
        "page_title=COALESCE(?, page_title), completed_at=? WHERE task_id=?",
        (
            status,
            preview,
            None,
            markdown_length,
            error_message,
            error_code,
            error_stage,
            http_status,
            duration_ms,
            page_title,
            _now(),
            task_id,
        ),
    )
    conn.commit()
    conn.close()


def get_task(task_id, tenant_id):
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM conversions WHERE task_id=? AND tenant_id=? AND deleted_at IS NULL",
        (task_id, tenant_id),
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def get_task_status(task_id, tenant_id):
    """Read task metadata without loading the potentially large Markdown body."""
    conn = get_db()
    columns = (
        "task_id, tenant_id, created_by, client_ip, status, filename, source_url, file_size, "
        "detected_format, markdown_length, created_at, completed_at, error_message, "
        "error_code, error_stage, http_status, duration_ms, page_title"
    )
    row = conn.execute(
        f"SELECT {columns} FROM conversions "
        "WHERE task_id=? AND tenant_id=? AND deleted_at IS NULL",
        (task_id, tenant_id),
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def get_history(tenant_id, page=1, limit=20, fmt=None):
    conn = get_db()
    offset = (page - 1) * limit
    columns = (
        "task_id, filename, source_url, file_size, detected_format, markdown_length, "
        "status, created_at, completed_at, error_message, error_code, error_stage, "
        "http_status, duration_ms, page_title"
    )
    if fmt:
        total = conn.execute(
            "SELECT COUNT(*) FROM conversions "
            "WHERE tenant_id=? AND detected_format=? AND deleted_at IS NULL",
            (tenant_id, fmt),
        ).fetchone()[0]
        rows = conn.execute(
            f"SELECT {columns} FROM conversions "
            "WHERE tenant_id=? AND detected_format=? AND deleted_at IS NULL "
            "ORDER BY created_at DESC LIMIT ? OFFSET ?",
            (tenant_id, fmt, limit, offset),
        ).fetchall()
    else:
        total = conn.execute(
            "SELECT COUNT(*) FROM conversions WHERE tenant_id=? AND deleted_at IS NULL",
            (tenant_id,),
        ).fetchone()[0]
        rows = conn.execute(
            f"SELECT {columns} FROM conversions "
            "WHERE tenant_id=? AND deleted_at IS NULL "
            "ORDER BY created_at DESC LIMIT ? OFFSET ?",
            (tenant_id, limit, offset),
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows], total


def soft_delete_task(task_id, tenant_id) -> str | None:
    """Soft-delete a task and return its pre-delete status, or None.

    The row is hidden from all user-visible reads immediately, while
    delete_expired_tasks still physically removes it after its TTL expires.
    Reading the status in the same transaction lets callers decide whether
    task artifacts are safe to remove (only terminal tasks).
    """
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT status FROM conversions "
            "WHERE task_id=? AND tenant_id=? AND deleted_at IS NULL",
            (task_id, tenant_id),
        ).fetchone()
        if row is None:
            conn.rollback()
            return None
        conn.execute(
            "UPDATE conversions SET deleted_at=? "
            "WHERE task_id=? AND tenant_id=? AND deleted_at IS NULL",
            (_now(), task_id, tenant_id),
        )
        conn.commit()
        return row["status"]
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def delete_task(task_id, tenant_id) -> bool:
    """Soft-delete a task so history deletion cannot reset quota usage."""
    return soft_delete_task(task_id, tenant_id) is not None


def delete_expired_tasks(cutoff_iso: str) -> list[str]:
    """Delete terminal tasks older than cutoff and return their identifiers."""
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        rows = conn.execute(
            "SELECT task_id FROM conversions "
            "WHERE status IN ('completed', 'failed') "
            "AND COALESCE(completed_at, created_at) < ?",
            (cutoff_iso,),
        ).fetchall()
        task_ids = [row["task_id"] for row in rows]
        if task_ids:
            conn.executemany(
                "DELETE FROM conversions WHERE task_id=?",
                [(task_id,) for task_id in task_ids],
            )
        conn.commit()
        return task_ids
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def expire_stale_tasks(cutoff_iso: str, now_iso: str) -> list[str]:
    """Fail non-terminal tasks created before cutoff; return their ids.

    A conversion normally finishes within CONVERSION_TIMEOUT_SECONDS, so a
    task still non-terminal many times that long afterwards is stuck (e.g.
    its worker died) and would never be reaped by delete_expired_tasks,
    which only considers terminal rows.
    """
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        rows = conn.execute(
            "SELECT task_id FROM conversions "
            "WHERE status NOT IN ('completed', 'failed') AND created_at < ?",
            (cutoff_iso,),
        ).fetchall()
        task_ids = [row["task_id"] for row in rows]
        if task_ids:
            conn.executemany(
                "UPDATE conversions SET status='failed', "
                "error_message='任务处理超时，请重试', "
                "error_code='CONVERSION_TIMEOUT', error_stage='worker', "
                "completed_at=? WHERE task_id=?",
                [(now_iso, task_id) for task_id in task_ids],
            )
        conn.commit()
        return task_ids
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def list_terminal_tasks_completed_before(cutoff_iso: str) -> list[str]:
    """Terminal task ids completed before cutoff (for upload-file expiry)."""
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT task_id FROM conversions "
            "WHERE status IN ('completed', 'failed') "
            "AND COALESCE(completed_at, created_at) < ?",
            (cutoff_iso,),
        ).fetchall()
        return [row["task_id"] for row in rows]
    finally:
        conn.close()


def list_all_task_ids() -> set[str]:
    """All task ids currently in the database (orphan-sweep reference set)."""
    conn = get_db()
    try:
        return {
            row["task_id"] for row in conn.execute("SELECT task_id FROM conversions")
        }
    finally:
        conn.close()


def get_dashboard_stats(tenant_id):
    conn = get_db()
    now = _dt.datetime.now(_dt.UTC)
    total_all = conn.execute(
        "SELECT COUNT(*) FROM conversions "
        "WHERE tenant_id=? AND deleted_at IS NULL",
        (tenant_id,),
    ).fetchone()[0]
    total_ok = conn.execute(
        "SELECT COUNT(*) FROM conversions "
        "WHERE tenant_id=? AND status='completed' AND deleted_at IS NULL",
        (tenant_id,),
    ).fetchone()[0]
    total_today = compute_quota_usage(
        conn, tenant_id, now, include_deleted=False
    )["used_today"]
    total_chars = conn.execute(
        "SELECT COALESCE(SUM(markdown_length), 0) FROM conversions "
        "WHERE tenant_id=? AND status='completed' AND deleted_at IS NULL",
        (tenant_id,),
    ).fetchone()[0]
    top = conn.execute(
        "SELECT detected_format, COUNT(*) as cnt FROM conversions "
        "WHERE tenant_id=? AND detected_format IS NOT NULL AND deleted_at IS NULL "
        "GROUP BY detected_format ORDER BY cnt DESC LIMIT 1",
        (tenant_id,),
    ).fetchone()
    recent = conn.execute(
        "SELECT task_id, filename, source_url, detected_format, markdown_length, "
        "status, created_at, duration_ms "
        "FROM conversions WHERE tenant_id=? AND deleted_at IS NULL "
        "ORDER BY created_at DESC LIMIT 5",
        (tenant_id,),
    ).fetchall()
    # Build a rolling 24-hour window in UTC. The previous query grouped by
    # hour-of-day over a lexicographic date comparison, which merged the same
    # hour from different days and could miss bins entirely.
    current_hour = now.replace(minute=0, second=0, microsecond=0)
    bucket_starts = [
        current_hour - _dt.timedelta(hours=23 - index) for index in range(24)
    ]
    window_start = bucket_starts[0].isoformat()
    window_end = (current_hour + _dt.timedelta(hours=1)).isoformat()
    hourly_rows = conn.execute(
        "SELECT strftime('%Y-%m-%dT%H', created_at) AS bucket, COUNT(*) AS cnt "
        "FROM conversions WHERE tenant_id=? AND deleted_at IS NULL "
        "AND julianday(created_at) >= julianday(?) "
        "AND julianday(created_at) < julianday(?) "
        "GROUP BY bucket",
        (tenant_id, window_start, window_end),
    ).fetchall()
    counts = {row["bucket"]: int(row["cnt"]) for row in hourly_rows}
    hourly = []
    for start in bucket_starts:
        key = start.strftime("%Y-%m-%dT%H")
        hourly.append(
            {
                "hour": start.strftime("%H"),
                "cnt": counts.get(key, 0),
                "start": start.isoformat(),
                "label": start.strftime("%m-%d %H:00"),
            }
        )
    conn.close()
    return {
        "total_conversions": total_all,
        "completed_conversions": total_ok,
        "today_conversions": total_today,
        "total_characters": total_chars,
        "success_rate": round((total_ok / total_all * 100), 1) if total_all > 0 else 0,
        "top_format": top[0] if top else None,
        "top_format_count": top[1] if top else 0,
        "recent": [dict(r) for r in recent],
        "hourly": hourly,
    }
