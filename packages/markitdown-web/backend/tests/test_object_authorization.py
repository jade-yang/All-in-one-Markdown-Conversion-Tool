from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.db import database as db


def test_tasks_history_and_delete_are_tenant_isolated():
    with TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "db" / "test.db"
        with patch.object(db, "DATABASE_PATH", db_path):
            db.init_db()
            db.save_task(
                task_id="task-1",
                tenant_id="tenant-a",
                created_by="user-a",
                client_ip="203.0.113.1",
                status="completed",
                filename="a.txt",
            )
            db.save_task(
                task_id="task-2",
                tenant_id="tenant-b",
                created_by="user-b",
                client_ip="203.0.113.1",
                status="completed",
                filename="b.txt",
            )

            assert (
                db.get_task_status("task-1", tenant_id="tenant-a")["filename"]
                == "a.txt"
            )
            assert db.get_task_status("task-1", tenant_id="tenant-b") is None
            assert db.get_history("tenant-a")[1] == 1
            assert db.get_history("tenant-b")[1] == 1
            assert db.delete_task("task-1", tenant_id="tenant-b") is False
            assert db.delete_task("task-1", tenant_id="tenant-a") is True


def test_legacy_rows_without_owner_remain_inaccessible():
    with TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "db" / "test.db"
        with patch.object(db, "DATABASE_PATH", db_path):
            conn = db.get_db()
            conn.execute(
                """
                CREATE TABLE conversions (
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
                """
            )
            conn.execute(
                "INSERT INTO conversions (task_id, client_ip, status, created_at) "
                "VALUES (?, ?, ?, ?)",
                ("legacy", "203.0.113.1", "completed", "2026-01-01T00:00:00+00:00"),
            )
            conn.commit()
            conn.close()

            db.init_db()
            assert db.get_task_status("legacy", tenant_id="tenant-a") is None
            assert db.get_history("tenant-a")[1] == 0
