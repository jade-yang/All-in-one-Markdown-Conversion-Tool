"""Persistent users, tenants, memberships, and opaque sessions."""

from __future__ import annotations

import datetime as _dt
import sqlite3
import uuid

from ..config import AUTH_SESSION_TTL_DAYS
from .database import _now, get_db


def init_auth_db() -> None:
    conn = get_db()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                email TEXT NOT NULL UNIQUE,
                display_name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS tenants (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                slug TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS memberships (
                tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK (role IN ('owner', 'admin', 'member')),
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL,
                PRIMARY KEY (tenant_id, user_id)
            );

            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                active_tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_memberships_user
                ON memberships(user_id, status);
            CREATE INDEX IF NOT EXISTS idx_sessions_user
                ON sessions(user_id);
            CREATE INDEX IF NOT EXISTS idx_sessions_expiry
                ON sessions(expires_at);
            """
        )
        conn.commit()
    finally:
        conn.close()


def create_user_with_tenant(
    *, email: str, display_name: str, password_hash: str, tenant_name: str | None = None
) -> dict[str, str]:
    user_id = uuid.uuid4().hex
    tenant_id = uuid.uuid4().hex
    created_at = _now()
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "INSERT INTO users (id, email, display_name, password_hash, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (user_id, email, display_name, password_hash, created_at),
        )
        conn.execute(
            "INSERT INTO tenants (id, name, slug, created_at) VALUES (?, ?, ?, ?)",
            (
                tenant_id,
                tenant_name or f"{display_name}'s workspace",
                f"tenant-{tenant_id}",
                created_at,
            ),
        )
        conn.execute(
            "INSERT INTO memberships (tenant_id, user_id, role, created_at) "
            "VALUES (?, ?, 'owner', ?)",
            (tenant_id, user_id, created_at),
        )
        conn.commit()
        return {"user_id": user_id, "tenant_id": tenant_id}
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        raise ValueError("EMAIL_EXISTS") from exc
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_user_by_email(email: str) -> dict | None:
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_user(user_id: str) -> dict | None:
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_memberships(user_id: str) -> list[dict]:
    conn = get_db()
    try:
        rows = conn.execute(
            """
            SELECT t.id AS tenant_id, t.name AS tenant_name, t.slug AS tenant_slug,
                   m.role, m.status, t.status AS tenant_status
            FROM memberships m
            JOIN tenants t ON t.id=m.tenant_id
            WHERE m.user_id=?
            ORDER BY m.created_at ASC
            """,
            (user_id,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_membership(tenant_id: str, user_id: str) -> dict | None:
    conn = get_db()
    try:
        row = conn.execute(
            """
            SELECT t.id AS tenant_id, t.name AS tenant_name, t.slug AS tenant_slug,
                   m.role, m.status, t.status AS tenant_status
            FROM memberships m
            JOIN tenants t ON t.id=m.tenant_id
            WHERE m.tenant_id=? AND m.user_id=?
            """,
            (tenant_id, user_id),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def create_session(user_id: str, tenant_id: str, token_hash: str) -> None:
    now = _dt.datetime.now(_dt.UTC)
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO sessions "
            "(token_hash, user_id, active_tenant_id, expires_at, created_at, last_seen_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                token_hash,
                user_id,
                tenant_id,
                (now + _dt.timedelta(days=AUTH_SESSION_TTL_DAYS)).isoformat(),
                now.isoformat(),
                now.isoformat(),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def get_session(token_hash: str) -> dict | None:
    conn = get_db()
    try:
        row = conn.execute(
            """
            SELECT s.*, u.email, u.display_name, u.status AS user_status
            FROM sessions s JOIN users u ON u.id=s.user_id
            WHERE s.token_hash=? AND s.expires_at>?
            """,
            (token_hash, _now()),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def authenticate_session(
    token_hash: str, requested_tenant_id: str | None = None
) -> dict | None:
    session = get_session(token_hash)
    if not session or session["user_status"] != "active":
        return None
    tenant_id = requested_tenant_id or session["active_tenant_id"]
    membership = get_membership(tenant_id, session["user_id"])
    if (
        not membership
        or membership["status"] != "active"
        or membership["tenant_status"] != "active"
    ):
        return None
    return {
        "session_id": token_hash,
        "user_id": session["user_id"],
        "email": session["email"],
        "display_name": session["display_name"],
        "tenant_id": membership["tenant_id"],
        "tenant_name": membership["tenant_name"],
        "role": membership["role"],
    }


def switch_session_tenant(token_hash: str, tenant_id: str) -> bool:
    session = get_session(token_hash)
    if not session:
        return False
    membership = get_membership(tenant_id, session["user_id"])
    if (
        not membership
        or membership["status"] != "active"
        or membership["tenant_status"] != "active"
    ):
        return False
    conn = get_db()
    try:
        conn.execute(
            "UPDATE sessions SET active_tenant_id=?, last_seen_at=? WHERE token_hash=?",
            (tenant_id, _now(), token_hash),
        )
        conn.commit()
        return True
    finally:
        conn.close()


def get_session_user_id(token_hash: str) -> str | None:
    """Resolve the account that owns a session token hash, if any."""
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT user_id FROM sessions WHERE token_hash=?", (token_hash,)
        ).fetchone()
        return row["user_id"] if row else None
    finally:
        conn.close()


def get_user_session_ids(user_id: str) -> list[str]:
    """Return all token hashes for an account (used to close live WS)."""
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT token_hash FROM sessions WHERE user_id=?", (user_id,)
        ).fetchall()
        return [row["token_hash"] for row in rows]
    finally:
        conn.close()


def delete_user_sessions(user_id: str) -> int:
    """Revoke every session for an account across all devices and tenants.

    Reuse this helper for any future password change or reset endpoint so
    credential rotation invalidates previously issued sessions.
    """
    conn = get_db()
    try:
        cursor = conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
        conn.commit()
        return max(cursor.rowcount, 0)
    finally:
        conn.close()


def delete_session(token_hash: str) -> None:
    conn = get_db()
    try:
        conn.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash,))
        conn.commit()
    finally:
        conn.close()


def delete_expired_sessions() -> int:
    conn = get_db()
    try:
        cursor = conn.execute("DELETE FROM sessions WHERE expires_at<=?", (_now(),))
        conn.commit()
        return cursor.rowcount
    finally:
        conn.close()
