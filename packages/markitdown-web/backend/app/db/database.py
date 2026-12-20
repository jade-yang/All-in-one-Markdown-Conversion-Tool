"""
Database layer — SQLite for conversion history (tenant-isolated)
"""

import datetime as _dt
import sqlite3
from pathlib import Path

from ..config import DATABASE_PATH, RESULT_PREVIEW_LIMIT
from ..storage_security import harden_existing_private_file, harden_private_file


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
            completed_at TEXT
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
        "INSERT OR REPLACE INTO conversions "
        "(task_id, tenant_id, created_by, client_ip, status, filename, source_url, file_size, "
        "detected_format, error_message, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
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
    task_id, status, markdown_text, markdown_length, error_message=None
):
    # Persist only a bounded preview. The full Markdown text is already saved
    # to the results directory and served from disk; storing it here would bloat
    # the database and make every completed task's write path O(megabytes).
    preview = (markdown_text or "")[:RESULT_PREVIEW_LIMIT] or None
    conn = get_db()
    conn.execute(
        "UPDATE conversions SET status=?, markdown_preview=?, markdown_full=?, "
        "markdown_length=?, error_message=?, completed_at=? WHERE task_id=?",
        (status, preview, None, markdown_length, error_message, _now(), task_id),
    )
    conn.commit()
    conn.close()


def get_task(task_id, tenant_id):
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM conversions WHERE task_id=? AND tenant_id=?",
        (task_id, tenant_id),
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def get_task_status(task_id, tenant_id):
    """Read task metadata without loading the potentially large Markdown body."""
    conn = get_db()
    columns = (
        "task_id, tenant_id, created_by, client_ip, status, filename, source_url, file_size, "
        "detected_format, markdown_length, created_at, completed_at, error_message"
    )
    row = conn.execute(
        f"SELECT {columns} FROM conversions WHERE task_id=? AND tenant_id=?",
        (task_id, tenant_id),
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def get_history(tenant_id, page=1, limit=20, fmt=None):
    conn = get_db()
    offset = (page - 1) * limit
    if fmt:
        total = conn.execute(
            "SELECT COUNT(*) FROM conversions WHERE tenant_id=? AND detected_format=?",
            (tenant_id, fmt),
        ).fetchone()[0]
        rows = conn.execute(
            "SELECT task_id, filename, file_size, detected_format, markdown_length, "
            "status, created_at, completed_at FROM conversions "
            "WHERE tenant_id=? AND detected_format=? "
            "ORDER BY created_at DESC LIMIT ? OFFSET ?",
            (tenant_id, fmt, limit, offset),
        ).fetchall()
    else:
        total = conn.execute(
            "SELECT COUNT(*) FROM conversions WHERE tenant_id=?", (tenant_id,)
        ).fetchone()[0]
        rows = conn.execute(
            "SELECT task_id, filename, file_size, detected_format, markdown_length, "
            "status, created_at, completed_at FROM conversions "
            "WHERE tenant_id=? ORDER BY created_at DESC LIMIT ? OFFSET ?",
            (tenant_id, limit, offset),
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows], total


def delete_task(task_id, tenant_id) -> bool:
    conn = get_db()
    cursor = conn.execute(
        "DELETE FROM conversions WHERE task_id=? AND tenant_id=?", (task_id, tenant_id)
    )
    deleted = cursor.rowcount > 0
    conn.commit()
    conn.close()
    return deleted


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
                "error_message='Task expired: exceeded stale processing limit', "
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
    today = _dt.datetime.now(_dt.UTC).strftime("%Y-%m-%d")
    total_all = conn.execute(
        "SELECT COUNT(*) FROM conversions WHERE tenant_id=?", (tenant_id,)
    ).fetchone()[0]
    total_ok = conn.execute(
        "SELECT COUNT(*) FROM conversions WHERE tenant_id=? AND status='completed'",
        (tenant_id,),
    ).fetchone()[0]
    total_today = conn.execute(
        "SELECT COUNT(*) FROM conversions WHERE tenant_id=? AND created_at LIKE ?",
        (tenant_id, f"{today}%"),
    ).fetchone()[0]
    total_chars = conn.execute(
        "SELECT COALESCE(SUM(markdown_length), 0) FROM conversions "
        "WHERE tenant_id=? AND status='completed'",
        (tenant_id,),
    ).fetchone()[0]
    top = conn.execute(
        "SELECT detected_format, COUNT(*) as cnt FROM conversions "
        "WHERE tenant_id=? AND detected_format IS NOT NULL "
        "GROUP BY detected_format ORDER BY cnt DESC LIMIT 1",
        (tenant_id,),
    ).fetchone()
    recent = conn.execute(
        "SELECT task_id, filename, detected_format, markdown_length, status, created_at "
        "FROM conversions WHERE tenant_id=? ORDER BY created_at DESC LIMIT 5",
        (tenant_id,),
    ).fetchall()
    hourly = conn.execute(
        "SELECT SUBSTR(created_at, 12, 2) as hour, COUNT(*) as cnt FROM conversions "
        "WHERE tenant_id=? AND created_at >= datetime('now', '-24 hours') "
        "GROUP BY hour ORDER BY hour",
        (tenant_id,),
    ).fetchall()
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
        "hourly": [dict(h) for h in hourly],
    }
