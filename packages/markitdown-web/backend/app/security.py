"""Authentication, tenant authorization, sessions, and trusted proxy handling."""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import os
import re
import secrets
import weakref
from dataclasses import dataclass
from http.cookies import SimpleCookie
from typing import Optional

from fastapi import HTTPException, Request, Response
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .config import AUTH_COOKIE_NAME, AUTH_HASH_MAX_CONCURRENCY, AUTH_SESSION_TTL_DAYS
from .db.auth import authenticate_session, get_session

OWNER_COOKIE_NAME = "markitdown_owner"
_OWNER_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")


def _trusted_proxy_networks() -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    value = os.getenv("TRUSTED_PROXIES", "127.0.0.1,::1")
    networks = []
    for item in value.split(","):
        item = item.strip()
        if not item:
            continue
        try:
            address = ipaddress.ip_address(item)
            networks.append(
                ipaddress.ip_network(
                    f"{address}/32" if address.version == 4 else f"{address}/128"
                )
            )
        except ValueError:
            try:
                networks.append(ipaddress.ip_network(item, strict=False))
            except ValueError:
                raise RuntimeError(f"Invalid TRUSTED_PROXIES entry: {item}") from None
    return networks


TRUSTED_PROXY_NETWORKS = _trusted_proxy_networks()


def new_owner_token() -> str:
    return secrets.token_urlsafe(32)


def owner_id_from_token(token: Optional[str]) -> Optional[str]:
    """Return the database-safe owner id for a well-formed bearer token."""
    if token is None or not _OWNER_TOKEN_RE.fullmatch(token):
        return None
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def request_owner_id(request: Request) -> Optional[str]:
    state_owner = getattr(request.state, "owner_id", None)
    if state_owner:
        return state_owner
    return owner_id_from_token(request.cookies.get(OWNER_COOKIE_NAME))


def require_owner_id(request: Request) -> str:
    owner_id = request_owner_id(request)
    if owner_id is None:
        raise RuntimeError("Owner session middleware did not run")
    return owner_id


_PASSWORD_SCHEME = "scrypt"
# OWASP minimum for scrypt is N=2^17, r=8, p=1 (~128 MiB per hash).
# Peak memory is bounded by AUTH_HASH_MAX_CONCURRENCY.
_PASSWORD_SCRYPT_N = 2**17
_PASSWORD_SCRYPT_R = 8
_PASSWORD_SCRYPT_P = 1
_PASSWORD_SCRYPT_MIN_N = 2**12
_PASSWORD_SCRYPT_MAXMEM = 256 * 1024 * 1024
_SESSION_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")


@dataclass(frozen=True)
class AuthContext:
    session_id: str
    user_id: str
    email: str
    display_name: str
    tenant_id: str
    tenant_name: str
    role: str


ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "owner": frozenset(
        {
            "conversion:create",
            "conversion:read",
            "conversion:delete",
            "dashboard:read",
            "feedback:write",
            "tenant:manage",
        }
    ),
    "admin": frozenset(
        {
            "conversion:create",
            "conversion:read",
            "conversion:delete",
            "dashboard:read",
            "feedback:write",
            "tenant:manage",
        }
    ),
    "member": frozenset(
        {
            "conversion:create",
            "conversion:read",
            "conversion:delete",
            "dashboard:read",
            "feedback:write",
        }
    ),
}


# Placeholder verified against unknown or inactive accounts so login spends the
# same scrypt work regardless of whether the email exists (enumeration timing).
DUMMY_PASSWORD_HASH = "$".join(
    [
        _PASSWORD_SCHEME,
        str(_PASSWORD_SCRYPT_N),
        str(_PASSWORD_SCRYPT_R),
        str(_PASSWORD_SCRYPT_P),
        "00" * 16,
        "00" * 32,
    ]
)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_PASSWORD_SCRYPT_N,
        r=_PASSWORD_SCRYPT_R,
        p=_PASSWORD_SCRYPT_P,
        dklen=32,
        maxmem=_PASSWORD_SCRYPT_MAXMEM,
    )
    return "$".join(
        [
            _PASSWORD_SCHEME,
            str(_PASSWORD_SCRYPT_N),
            str(_PASSWORD_SCRYPT_R),
            str(_PASSWORD_SCRYPT_P),
            salt.hex(),
            digest.hex(),
        ]
    )


def _parse_password_hash(
    encoded: str,
) -> tuple[int, int, int, bytes, bytes] | None:
    try:
        scheme, n_raw, r_raw, p_raw, salt_hex, digest_hex = encoded.split("$")
        if scheme != _PASSWORD_SCHEME:
            return None
        n, r, p = int(n_raw), int(r_raw), int(p_raw)
        # Only power-of-two N within a bounded range is accepted; current and
        # legacy hashes remain verifiable without allowing oversized params.
        if n < _PASSWORD_SCRYPT_MIN_N or n > _PASSWORD_SCRYPT_N:
            return None
        if n & (n - 1):
            return None
        if r != _PASSWORD_SCRYPT_R or p != _PASSWORD_SCRYPT_P:
            return None
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except (AttributeError, ValueError, TypeError):
        return None
    if len(salt) != 16 or len(expected) != 32:
        return None
    return n, r, p, salt, expected


def verify_password(password: str, encoded: str) -> bool:
    parsed = _parse_password_hash(encoded)
    if parsed is None:
        return False
    n, r, p, salt, expected = parsed
    try:
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=32,
            maxmem=_PASSWORD_SCRYPT_MAXMEM,
        )
    except (ValueError, TypeError, MemoryError):
        return False
    return secrets.compare_digest(actual, expected)


def password_needs_rehash(encoded: str) -> bool:
    parsed = _parse_password_hash(encoded)
    if parsed is None:
        return True
    n, r, p, _, _ = parsed
    return (n, r, p) != (
        _PASSWORD_SCRYPT_N,
        _PASSWORD_SCRYPT_R,
        _PASSWORD_SCRYPT_P,
    )


# scrypt is CPU- and memory-hard; run it off the event loop on a bounded pool
# so concurrent login/registration bursts cannot stall or exhaust the worker.
_PASSWORD_HASH_SEMAPHORES: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore]" = (
    weakref.WeakKeyDictionary()
)


def _password_hash_semaphore() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    semaphore = _PASSWORD_HASH_SEMAPHORES.get(loop)
    if semaphore is None:
        semaphore = asyncio.Semaphore(AUTH_HASH_MAX_CONCURRENCY)
        _PASSWORD_HASH_SEMAPHORES[loop] = semaphore
    return semaphore


async def _run_password_work(function, *args):
    async with _password_hash_semaphore():
        return await asyncio.to_thread(function, *args)


async def hash_password_async(password: str) -> str:
    return await _run_password_work(hash_password, password)


async def verify_password_async(password: str, encoded: str) -> bool:
    return await _run_password_work(verify_password, password, encoded)


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def session_token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def _session_token_from_scope(scope: Scope) -> Optional[str]:
    headers = Headers(scope=scope)
    authorization = headers.get("authorization", "")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() == "bearer" and token.strip():
        return token.strip()
    cookie_header = headers.get("cookie")
    if not cookie_header:
        return None
    cookie = SimpleCookie()
    try:
        cookie.load(cookie_header)
    except Exception:
        return None
    morsel = cookie.get(AUTH_COOKIE_NAME)
    return morsel.value if morsel else None


def request_session_token(request: Request) -> Optional[str]:
    return _session_token_from_scope(request.scope)


def scope_auth(scope: Scope) -> Optional[AuthContext]:
    state = scope.get("state", {})
    return (
        state.get("auth") if isinstance(state, dict) else getattr(state, "auth", None)
    )


def require_auth(request: Request) -> AuthContext:
    context = scope_auth(request.scope)
    if context is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    return context


def require_scope_auth(scope: Scope) -> AuthContext:
    context = scope_auth(scope)
    if context is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    return context


def require_permission(permission: str):
    def dependency(request: Request) -> AuthContext:
        context = require_auth(request)
        if permission not in ROLE_PERMISSIONS.get(context.role, frozenset()):
            raise HTTPException(status_code=403, detail="Permission denied")
        return context

    return dependency


def set_session_cookie(response: Response, request: Request, token: str) -> None:
    response.set_cookie(
        AUTH_COOKIE_NAME,
        token,
        max_age=60 * 60 * 24 * AUTH_SESSION_TTL_DAYS,
        path="/",
        httponly=True,
        samesite="lax",
        secure=request_is_secure(request),
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(AUTH_COOKIE_NAME, path="/", httponly=True, samesite="lax")


def _is_public_path(path: str) -> bool:
    normalized = path.rstrip("/") or "/"
    return normalized in {
        "/api/v1/health",
        "/api/v1/formats",
        "/api/v1/auth/login",
        "/api/v1/auth/register",
        "/docs",
        "/redoc",
        "/openapi.json",
    }


class AuthMiddleware:
    """Authenticate once and bind every protected request to one tenant."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        if scope["type"] == "http" and scope.get("method") == "OPTIONS":
            await self.app(scope, receive, send)
            return
        if _is_public_path(scope.get("path", "")):
            scope.setdefault("state", {})["auth"] = None
            await self.app(scope, receive, send)
            return

        token = _session_token_from_scope(scope)
        if token is None or not _SESSION_TOKEN_RE.fullmatch(token):
            await self._deny(
                scope, receive, send, status=401, detail="Authentication required"
            )
            return

        token_hash = session_token_hash(token)
        session = await asyncio.to_thread(get_session, token_hash)
        if session is None or session["user_status"] != "active":
            await self._deny(scope, receive, send, status=401, detail="Invalid session")
            return

        requested_tenant = Headers(scope=scope).get("x-tenant-id")
        payload = await asyncio.to_thread(
            authenticate_session, token_hash, requested_tenant
        )
        if payload is None:
            await self._deny(
                scope, receive, send, status=403, detail="Tenant access denied"
            )
            return

        scope.setdefault("state", {})["auth"] = AuthContext(**payload)
        await self.app(scope, receive, send)

    async def _deny(
        self, scope: Scope, receive: Receive, send: Send, *, status: int, detail: str
    ) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        response = JSONResponse(
            {"detail": detail},
            status_code=status,
            headers={"WWW-Authenticate": "Bearer"} if status == 401 else None,
        )
        await response(scope, receive, send)


def _is_trusted_proxy(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return any(ip in network for network in TRUSTED_PROXY_NETWORKS)


def get_scope_client_ip(scope: Scope) -> str:
    """Read a client IP from an HTTP or WebSocket ASGI scope safely."""
    peer = scope.get("client", ("unknown", 0))[0] or "unknown"
    if peer == "unknown" or not _is_trusted_proxy(peer):
        return peer

    headers = Headers(scope=scope)
    forwarded = headers.get("x-forwarded-for")
    if forwarded:
        chain = [part.strip() for part in forwarded.split(",") if part.strip()]
        for candidate in reversed(chain):
            try:
                ipaddress.ip_address(candidate)
            except ValueError:
                return peer
            if not _is_trusted_proxy(candidate):
                return str(ipaddress.ip_address(candidate))
        # Every hop in the chain is a trusted proxy. Never fall back to the
        # left-most (client-controlled) entry; keep the verified direct peer.
        return peer

    real_ip = headers.get("x-real-ip")
    if real_ip:
        try:
            return str(ipaddress.ip_address(real_ip.strip()))
        except ValueError:
            pass
    return peer


def get_client_ip(request: Request) -> str:
    """Read the client IP only when the direct peer is a trusted proxy."""
    return get_scope_client_ip(request.scope)


def request_is_secure(request: Request) -> bool:
    if request.url.scheme == "https":
        return True
    peer = request.client.host if request.client else "unknown"
    return (
        _is_trusted_proxy(peer)
        and request.headers.get("x-forwarded-proto", "")
        .split(",", 1)[0]
        .strip()
        .lower()
        == "https"
    )


def _owner_token_from_scope(scope: Scope) -> Optional[str]:
    cookie_header = Headers(scope=scope).get("cookie")
    if not cookie_header:
        return None
    cookie = SimpleCookie()
    try:
        cookie.load(cookie_header)
    except Exception:
        return None
    morsel = cookie.get(OWNER_COOKIE_NAME)
    return morsel.value if morsel else None


class OwnerSessionMiddleware:
    """Attach an unguessable anonymous owner id to every request.

    The cookie is a bearer capability, never an IP address. Only its SHA-256
    digest is persisted, so a database leak does not disclose usable cookies.
    """

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        token = _owner_token_from_scope(scope)
        owner_id = owner_id_from_token(token)
        new_token = None
        if owner_id is None:
            if scope["type"] == "websocket":
                # WebSocket handshakes cannot safely rotate credentials.
                scope.setdefault("state", {})["owner_id"] = None
                await self.app(scope, receive, send)
                return
            token = new_owner_token()
            owner_id = owner_id_from_token(token)
            new_token = token

        scope.setdefault("state", {})["owner_id"] = owner_id

        async def send_with_cookie(message: Message) -> None:
            if message["type"] == "http.response.start" and new_token is not None:
                headers = MutableHeaders(scope=message)
                secure = ""
                if scope.get("scheme") == "https":
                    secure = "; Secure"
                elif _is_trusted_proxy(scope.get("client", ("", 0))[0] or ""):
                    forwarded_proto = (
                        Headers(scope=scope)
                        .get("x-forwarded-proto", "")
                        .split(",", 1)[0]
                        .strip()
                        .lower()
                    )
                    if forwarded_proto == "https":
                        secure = "; Secure"
                headers.append(
                    "set-cookie",
                    f"{OWNER_COOKIE_NAME}={new_token}; Path=/; Max-Age=15552000; "
                    f"HttpOnly; SameSite=Lax{secure}",
                )
            await send(message)

        await self.app(scope, receive, send_with_cookie)
