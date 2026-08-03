"""
Database layer — SQLite for conversion history (IP-isolated)
"""

import sqlite3
import datetime as _dt
from pathlib import Path
from ..config import DATABASE_PATH, RESULT_PREVIEW_LIMIT

def _now() -> str:
    return _dt.datetime.now(_dt.UTC).isoformat()

def get_db() -> sqlite3.Connection:
    db_path = Path(DATABASE_PATH)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn

def init_db():
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS conversions (
            task_id TEXT PRIMARY KEY,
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
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_client_ip ON conversions(client_ip)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_client_created ON conversions(client_ip, created_at DESC)")
    conn.commit()
    conn.close()

def save_task(task_id, client_ip, status, filename=None, source_url=None, file_size=None, detected_format=None, error_message=None):
    conn = get_db()
    conn.execute("INSERT OR REPLACE INTO conversions (task_id, client_ip, status, filename, source_url, file_size, detected_format, error_message, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (task_id, client_ip, status, filename, source_url, file_size, detected_format, error_message, _now()))
    conn.commit()
    conn.close()

def update_task_result(task_id, status, markdown_text, markdown_length, error_message=None):
    # Persist only a bounded preview. The full Markdown text is already saved
    # to the results directory and served from disk; storing it here would bloat
    # the database and make every completed task's write path O(megabytes).
    preview = (markdown_text or "")[:RESULT_PREVIEW_LIMIT] or None
    conn = get_db()
    conn.execute("UPDATE conversions SET status=?, markdown_preview=?, markdown_full=?, markdown_length=?, error_message=?, completed_at=? WHERE task_id=?",
        (status, preview, None, markdown_length, error_message, _now(), task_id))
    conn.commit()
    conn.close()

def get_task(task_id, client_ip=None):
    conn = get_db()
    if client_ip:
        row = conn.execute("SELECT * FROM conversions WHERE task_id=? AND client_ip=?", (task_id, client_ip)).fetchone()
    else:
        row = conn.execute("SELECT * FROM conversions WHERE task_id=?", (task_id,)).fetchone()
    conn.close()
    return dict(row) if row else None

def get_task_status(task_id, client_ip=None):
    """Read task metadata without loading the potentially large Markdown body."""
    conn = get_db()
    columns = "task_id, client_ip, status, filename, source_url, file_size, detected_format, markdown_length, created_at, completed_at, error_message"
    if client_ip:
        row = conn.execute(f"SELECT {columns} FROM conversions WHERE task_id=? AND client_ip=?", (task_id, client_ip)).fetchone()
    else:
        row = conn.execute(f"SELECT {columns} FROM conversions WHERE task_id=?", (task_id,)).fetchone()
    conn.close()
    return dict(row) if row else None

def get_history(client_ip, page=1, limit=20, fmt=None):
    conn = get_db()
    offset = (page - 1) * limit
    if fmt:
        total = conn.execute("SELECT COUNT(*) FROM conversions WHERE client_ip=? AND detected_format=?", (client_ip, fmt)).fetchone()[0]
        rows = conn.execute("SELECT task_id, filename, file_size, detected_format, markdown_length, status, created_at, completed_at FROM conversions WHERE client_ip=? AND detected_format=? ORDER BY created_at DESC LIMIT ? OFFSET ?", (client_ip, fmt, limit, offset)).fetchall()
    else:
        total = conn.execute("SELECT COUNT(*) FROM conversions WHERE client_ip=?", (client_ip,)).fetchone()[0]
        rows = conn.execute("SELECT task_id, filename, file_size, detected_format, markdown_length, status, created_at, completed_at FROM conversions WHERE client_ip=? ORDER BY created_at DESC LIMIT ? OFFSET ?", (client_ip, limit, offset)).fetchall()
    conn.close()
    return [dict(r) for r in rows], total

def delete_task(task_id, client_ip):
    conn = get_db()
    conn.execute("DELETE FROM conversions WHERE task_id=? AND client_ip=?", (task_id, client_ip))
    conn.commit()
    conn.close()

def get_dashboard_stats(client_ip):
    conn = get_db()
    today = _dt.datetime.now(_dt.UTC).strftime("%Y-%m-%d")
    total_all = conn.execute("SELECT COUNT(*) FROM conversions WHERE client_ip=?", (client_ip,)).fetchone()[0]
    total_ok = conn.execute("SELECT COUNT(*) FROM conversions WHERE client_ip=? AND status='completed'", (client_ip,)).fetchone()[0]
    total_today = conn.execute("SELECT COUNT(*) FROM conversions WHERE client_ip=? AND created_at LIKE ?", (client_ip, f"{today}%")).fetchone()[0]
    total_chars = conn.execute("SELECT COALESCE(SUM(markdown_length), 0) FROM conversions WHERE client_ip=? AND status='completed'", (client_ip,)).fetchone()[0]
    top = conn.execute("SELECT detected_format, COUNT(*) as cnt FROM conversions WHERE client_ip=? AND detected_format IS NOT NULL GROUP BY detected_format ORDER BY cnt DESC LIMIT 1", (client_ip,)).fetchone()
    recent = conn.execute("SELECT task_id, filename, detected_format, markdown_length, status, created_at FROM conversions WHERE client_ip=? ORDER BY created_at DESC LIMIT 5", (client_ip,)).fetchall()
    hourly = conn.execute("SELECT SUBSTR(created_at, 12, 2) as hour, COUNT(*) as cnt FROM conversions WHERE client_ip=? AND created_at >= datetime('now', '-24 hours') GROUP BY hour ORDER BY hour", (client_ip,)).fetchall()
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
