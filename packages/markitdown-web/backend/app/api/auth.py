"""Account registration, login, tenant selection, and logout."""

from __future__ import annotations

import asyncio
import re

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from ..config import REGISTRATION_ENABLED
from ..db import auth as auth_db
from ..security import (
    DUMMY_PASSWORD_HASH,
    AuthContext,
    PasswordHashSaturated,
    clear_session_cookie,
    get_client_ip,
    hash_password_async,
    is_valid_session_token,
    new_session_token,
    request_session_token,
    require_auth,
    session_token_hash,
    set_session_cookie,
    verify_password_async,
)
from ..services import auth_limiter
from ..services.auth_limiter import AuthRateLimited
from ..ws.manager import ws_manager

router = APIRouter()
# ASCII dot-atom local part + hostname labels with an alphabetic TLD.
# Rejects IP literals (a@[127.0.0.1], x@1.2.3.4), control characters,
# leading/trailing/consecutive dots, and malformed domain labels.
_EMAIL_RE = re.compile(
    r"\A[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*"
    r"@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}\Z"
)


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=12, max_length=128)
    display_name: str = Field(..., min_length=1, max_length=80)
    tenant_name: str | None = Field(None, max_length=80)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=1, max_length=128)


class SwitchTenantRequest(BaseModel):
    tenant_id: str = Field(..., min_length=1, max_length=64)


def _normalize_email(value: str) -> str:
    """Strict normalization used for registration only."""
    email = value.strip().lower()
    if len(email) > 254 or not _EMAIL_RE.fullmatch(email):
        raise HTTPException(status_code=422, detail="Invalid email address")
    local_part, _, _ = email.partition("@")
    if len(local_part) > 64:
        raise HTTPException(status_code=422, detail="Invalid email address")
    return email


def _normalize_login_email(value: str) -> str:
    """Minimal normalization for login so legacy pre-hardening rows still work."""
    email = value.strip().lower()
    if not email or len(email) > 254:
        raise HTTPException(status_code=422, detail="Invalid email address")
    return email


def _payload(context: AuthContext, access_token: str | None = None) -> dict:
    memberships = [
        {
            "tenant_id": item["tenant_id"],
            "tenant_name": item["tenant_name"],
            "tenant_slug": item["tenant_slug"],
            "role": item["role"],
        }
        for item in auth_db.get_memberships(context.user_id)
        if item["status"] == "active" and item["tenant_status"] == "active"
    ]
    payload = {
        "user": {
            "id": context.user_id,
            "email": context.email,
            "display_name": context.display_name,
        },
        "active_tenant": {
            "id": context.tenant_id,
            "name": context.tenant_name,
            "role": context.role,
        },
        "memberships": memberships,
    }
    if access_token is not None:
        payload.update({"access_token": access_token, "token_type": "bearer"})
    return payload


def _rate_limited(exc: AuthRateLimited) -> HTTPException:
    return HTTPException(
        status_code=429,
        detail=exc.message,
        headers={"Retry-After": str(exc.retry_after)},
    )


def _hash_saturated(exc: PasswordHashSaturated) -> HTTPException:
    return HTTPException(
        status_code=503,
        detail=exc.message,
        headers={"Retry-After": str(exc.retry_after)},
    )


def _create_login_session(user_id: str, tenant_id: str) -> tuple[str, AuthContext]:
    token = new_session_token()
    token_hash = session_token_hash(token)
    auth_db.create_session(user_id, tenant_id, token_hash)
    context = auth_db.authenticate_session(token_hash)
    if context is None:
        raise HTTPException(status_code=500, detail="Could not create session")
    return token, AuthContext(**context)


@router.post("/register", status_code=201)
async def register(body: RegisterRequest, response: Response, request: Request):
    if not REGISTRATION_ENABLED:
        raise HTTPException(status_code=403, detail="Registration is disabled")
    try:
        auth_limiter.begin_register_attempt(get_client_ip(request))
    except AuthRateLimited as exc:
        raise _rate_limited(exc) from exc
    email = _normalize_email(body.email)
    display_name = body.display_name.strip()
    if not display_name:
        raise HTTPException(status_code=422, detail="Display name is required")
    try:
        password_hash = await hash_password_async(body.password, priority="register")
    except PasswordHashSaturated as exc:
        raise _hash_saturated(exc) from exc
    try:
        identity = auth_db.create_user_with_tenant(
            email=email,
            display_name=display_name,
            password_hash=password_hash,
            tenant_name=(body.tenant_name or "").strip() or None,
        )
    except ValueError as exc:
        if str(exc) == "EMAIL_EXISTS":
            raise HTTPException(
                status_code=409, detail="Email already registered"
            ) from exc
        raise
    token, context = _create_login_session(identity["user_id"], identity["tenant_id"])
    set_session_cookie(response, request, token)
    return _payload(context, token)


@router.post("/login")
async def login(body: LoginRequest, response: Response, request: Request):
    email = _normalize_login_email(body.email)
    try:
        attempt = auth_limiter.begin_login_attempt(get_client_ip(request), email)
    except AuthRateLimited as exc:
        raise _rate_limited(exc) from exc
    try:
        user = await asyncio.to_thread(auth_db.get_user_by_email, email)
        password_ok = False
        if user is not None and user["status"] == "active":
            password_ok = await verify_password_async(
                body.password, user["password_hash"], priority="login"
            )
        else:
            # Spend equivalent scrypt work for unknown/inactive accounts so
            # response timing cannot enumerate registered emails.
            await verify_password_async(
                body.password, DUMMY_PASSWORD_HASH, priority="login"
            )
        if user is None or user["status"] != "active" or not password_ok:
            retry_after = auth_limiter.record_login_failure(attempt)
            if retry_after is not None:
                raise _rate_limited(
                    AuthRateLimited(
                        retry_after,
                        "Too many failed sign-in attempts. Please try again later.",
                    )
                )
            raise HTTPException(status_code=401, detail="Invalid email or password")
        auth_limiter.record_login_success(attempt)
    except PasswordHashSaturated as exc:
        raise _hash_saturated(exc) from exc
    finally:
        auth_limiter.abandon_login_attempt(attempt)
    memberships = [
        item
        for item in auth_db.get_memberships(user["id"])
        if item["status"] == "active" and item["tenant_status"] == "active"
    ]
    if not memberships:
        raise HTTPException(status_code=403, detail="No active tenant membership")
    token, context = _create_login_session(user["id"], memberships[0]["tenant_id"])
    set_session_cookie(response, request, token)
    return _payload(context, token)


@router.get("/me")
async def me(request: Request):
    return _payload(require_auth(request))


@router.post("/switch-tenant")
async def switch_tenant(body: SwitchTenantRequest, request: Request):
    require_auth(request)
    token = request_session_token(request)
    if token is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    token_hash = session_token_hash(token)
    if not auth_db.switch_session_tenant(token_hash, body.tenant_id):
        raise HTTPException(status_code=403, detail="Tenant access denied")
    context = auth_db.authenticate_session(token_hash, body.tenant_id)
    if context is None:
        raise HTTPException(status_code=403, detail="Tenant access denied")
    return _payload(AuthContext(**context))


@router.post("/logout")
async def logout(response: Response, request: Request):
    token = request_session_token(request)
    if is_valid_session_token(token):
        token_hash = session_token_hash(token)
        user_id = await asyncio.to_thread(auth_db.get_session_user_id, token_hash)
        if user_id is not None:
            # End the account's entire session family, not just the token that
            # happened to call logout (shared devices, leaked bearer tokens).
            session_ids = await asyncio.to_thread(
                auth_db.get_user_session_ids, user_id
            )
            await asyncio.to_thread(auth_db.delete_user_sessions, user_id)
            await ws_manager.close_sessions(session_ids)
    clear_session_cookie(response)
    return {"ok": True}
