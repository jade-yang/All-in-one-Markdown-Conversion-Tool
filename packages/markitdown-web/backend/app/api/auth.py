"""Account registration, login, tenant selection, and logout."""

from __future__ import annotations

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
    new_session_token,
    password_needs_rehash,
    request_session_token,
    require_auth,
    session_token_hash,
    set_session_cookie,
    verify_password_async,
)
from ..services import auth_limiter
from ..services.auth_limiter import AuthRateLimited

router = APIRouter()
_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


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
    email = value.strip().lower()
    if not _EMAIL_RE.fullmatch(email):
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


def _create_login_session(user_id: str, tenant_id: str) -> tuple[str, AuthContext]:
    token = new_session_token()
    token_hash = session_token_hash(token)
    auth_db.create_session(user_id, tenant_id, token_hash)
    context = auth_db.authenticate_session(token_hash)
    if context is None:
        raise HTTPException(status_code=500, detail="Could not create session")
    return token, AuthContext(**context)


def _revoke_presented_session(request: Request) -> None:
    """Invalidate a session token presented on the login/registration request."""
    token = request_session_token(request)
    if token is not None and re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        auth_db.delete_session(session_token_hash(token))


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


_REGISTRATION_ACCEPTED = (
    "If the address is not already registered, the account has been created. "
    "Please sign in."
)


@router.post("/register", status_code=202)
async def register(body: RegisterRequest, request: Request):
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
    # Hash unconditionally before the existence check so registering a known or
    # unknown address takes the same scrypt time and returns the same response.
    try:
        password_hash = await hash_password_async(body.password, priority="register")
    except PasswordHashSaturated as exc:
        raise _hash_saturated(exc) from exc
    try:
        auth_db.create_user_with_tenant(
            email=email,
            display_name=display_name,
            password_hash=password_hash,
            tenant_name=(body.tenant_name or "").strip() or None,
        )
    except ValueError as exc:
        if str(exc) != "EMAIL_EXISTS":
            raise
    return {"detail": _REGISTRATION_ACCEPTED}


@router.post("/login")
async def login(body: LoginRequest, response: Response, request: Request):
    email = _normalize_email(body.email)
    try:
        attempt = auth_limiter.begin_login_attempt(get_client_ip(request), email)
    except AuthRateLimited as exc:
        raise _rate_limited(exc) from exc
    try:
        user = auth_db.get_user_by_email(email)
        password_ok = False
        if user is not None and user["status"] == "active":
            stored_hash = user["password_hash"]
            needs_rehash = password_needs_rehash(stored_hash)
            password_ok = await verify_password_async(body.password, stored_hash)
            if password_ok and needs_rehash:
                # Transparently upgrade legacy parameter hashes after a successful
                # login; the plaintext password is only available here.
                upgraded_hash = await hash_password_async(body.password)
                auth_db.update_password_hash(user["id"], upgraded_hash)
            elif not password_ok and needs_rehash:
                # Keep timing comparable to current-parameter accounts so legacy
                # hashes do not reintroduce a login timing oracle.
                await verify_password_async(body.password, DUMMY_PASSWORD_HASH)
        else:
            # Spend the same scrypt work for unknown/inactive accounts so response
            # timing cannot be used to enumerate registered emails.
            await verify_password_async(body.password, DUMMY_PASSWORD_HASH)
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
    _revoke_presented_session(request)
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
    if token is not None:
        auth_db.delete_session(session_token_hash(token))
    clear_session_cookie(response)
    return {"ok": True}
