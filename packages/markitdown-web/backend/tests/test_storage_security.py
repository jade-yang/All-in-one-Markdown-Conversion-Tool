import os
import stat

import pytest

from app.db import database as db


def test_sqlite_connections_use_safe_pragmas(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "db" / "main.db")
    db.init_db()

    conn = db.get_db()
    assert conn.execute("PRAGMA trusted_schema").fetchone()[0] == 0
    assert conn.execute("PRAGMA secure_delete").fetchone()[0] == 1
    conn.close()


@pytest.mark.skipif(
    os.name == "nt", reason="POSIX permission bits are not available on Windows"
)
def test_sqlite_files_and_directories_are_private(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "db" / "main.db")
    db.init_db()

    for path in (
        tmp_path / "db",
        tmp_path / "db" / "main.db",
    ):
        assert stat.S_IMODE(path.stat().st_mode) & 0o077 == 0
