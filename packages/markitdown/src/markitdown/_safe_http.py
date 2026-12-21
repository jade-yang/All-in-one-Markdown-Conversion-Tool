"""SSRF-safe HTTP downloads with per-hop validation and DNS pinning."""

from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
import time
import zlib
from dataclasses import dataclass
from typing import Mapping
from urllib.parse import urljoin, urlsplit


class SafeUrlError(ValueError):
    """Raised when a URL violates the outbound download policy.

    ``str(exc)`` is always a user-safe message. Structured metadata is kept in
    attributes so callers can log it and show actionable errors without
    exposing internal exception details to end users.
    """

    def __init__(
        self,
        message: str,
        *,
        code: str = "FETCH_FAILED",
        stage: str = "fetch",
        http_status: int | None = None,
        retryable: bool = False,
        detail: str | None = None,
    ):
        super().__init__(message)
        self.message = message
        self.code = code
        self.stage = stage
        self.http_status = http_status
        self.retryable = retryable
        self.detail = detail


@dataclass(frozen=True)
class DownloadedResource:
    content: bytes
    final_url: str
    headers: Mapping[str, str]


@dataclass(frozen=True)
class DownloadTarget:
    url: str
    scheme: str
    hostname: str
    port: int
    path: str
    ip: str
    family: int


def validate_url_syntax(
    url: str,
    *,
    max_url_length: int = 2048,
    allowed_ports: tuple[int, ...] | set[int] = (80, 443),
) -> tuple[str, str, int, str]:
    """Validate URL structure without performing DNS or opening a socket."""
    if not url or len(url) > max_url_length:
        raise SafeUrlError(
            "URL 无效或过长", code="INVALID_URL", stage="validate"
        )
    try:
        parsed = urlsplit(url)
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError as exc:
        raise SafeUrlError(
            "URL 格式无效", code="INVALID_URL", stage="validate", detail=str(exc)
        ) from exc
    if parsed.scheme not in ("http", "https"):
        raise SafeUrlError(
            "仅支持 http/https 协议", code="INVALID_URL", stage="validate"
        )
    if not parsed.hostname:
        raise SafeUrlError(
            "URL 缺少主机名", code="INVALID_URL", stage="validate"
        )
    if parsed.username is not None or parsed.password is not None:
        raise SafeUrlError(
            "URL 不允许包含凭据", code="INVALID_URL", stage="validate"
        )
    if port not in allowed_ports:
        raise SafeUrlError(
            "目标端口被禁止访问", code="URL_BLOCKED", stage="validate"
        )
    hostname = parsed.hostname.rstrip(".")
    if not hostname:
        raise SafeUrlError(
            "URL 缺少主机名", code="INVALID_URL", stage="validate"
        )
    path = parsed.path or "/"
    if parsed.query:
        path += "?" + parsed.query
    return parsed.scheme, hostname, port, path


def _blocked_ip(value: str) -> bool:
    ip = ipaddress.ip_address(value)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return not ip.is_global


def _connect_pinned(target: DownloadTarget, timeout: float) -> socket.socket:
    sock = socket.socket(target.family, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect((target.ip, target.port))
        return sock
    except Exception:
        sock.close()
        raise


class _DeferredCloseMixin:
    """Keep the socket open while the response body is being read.

    ``http.client.HTTPConnection.getresponse()`` calls ``close()`` immediately
    for responses that announce ``Connection: close``. The response still owns
    an OS-level duplicate of the socket, but the Python socket object is marked
    closed, so a later ``settimeout()`` raises ``OSError`` (WinError 10038 on
    Windows) and aborts the download. Deferring the close avoids that race.
    """

    _defer_close = False

    def close(self) -> None:
        if self._defer_close:
            return
        super().close()


class _PinnedHTTPConnection(_DeferredCloseMixin, http.client.HTTPConnection):
    def __init__(self, target: DownloadTarget, timeout: float):
        super().__init__(target.hostname, target.port, timeout=timeout)
        self._target = target

    def connect(self) -> None:
        self.sock = _connect_pinned(self._target, self.timeout)


class _PinnedHTTPSConnection(_DeferredCloseMixin, http.client.HTTPSConnection):
    def __init__(self, target: DownloadTarget, timeout: float):
        context = ssl.create_default_context()
        super().__init__(target.hostname, target.port, timeout=timeout, context=context)
        self._target = target

    def connect(self) -> None:
        raw_sock = _connect_pinned(self._target, self.timeout)
        try:
            self.sock = self._context.wrap_socket(
                raw_sock, server_hostname=self._target.hostname
            )
        except Exception:
            raw_sock.close()
            raise


def _decompressor_for(encoding: str):
    if encoding in ("", "identity"):
        return None
    if encoding in ("gzip", "x-gzip"):
        return zlib.decompressobj(16 + zlib.MAX_WBITS)
    if encoding == "deflate":
        return zlib.decompressobj()
    raise SafeUrlError(
        "URL 响应使用了不支持的压缩编码",
        code="UNSUPPORTED_ENCODING",
        stage="fetch",
        detail=f"content-encoding={encoding}",
    )


class SafeHttpDownloader:
    def __init__(
        self,
        *,
        max_bytes: int = 50 * 1024 * 1024,
        allowed_ports: tuple[int, ...] | set[int] = (80, 443),
        connect_timeout: float = 10.0,
        read_timeout: float = 15.0,
        total_timeout: float = 60.0,
        max_redirects: int = 5,
        max_url_length: int = 2048,
        max_retries: int = 1,
    ):
        self.max_bytes = max_bytes
        self.allowed_ports = set(allowed_ports)
        self.connect_timeout = connect_timeout
        self.read_timeout = read_timeout
        self.total_timeout = total_timeout
        self.max_redirects = max_redirects
        self.max_url_length = max_url_length
        self.max_retries = max(0, max_retries)

    def validate_target(self, url: str) -> DownloadTarget:
        scheme, hostname, port, path = validate_url_syntax(
            url,
            max_url_length=self.max_url_length,
            allowed_ports=self.allowed_ports,
        )
        try:
            literal_ip = ipaddress.ip_address(hostname)
        except ValueError:
            literal_ip = None

        if literal_ip is not None:
            if _blocked_ip(str(literal_ip)):
                raise SafeUrlError(
                    "禁止访问内网或保留地址", code="URL_BLOCKED", stage="validate"
                )
            family = socket.AF_INET if literal_ip.version == 4 else socket.AF_INET6
            resolved = [(family, str(literal_ip))]
        else:
            try:
                infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
            except socket.gaierror as exc:
                raise SafeUrlError(
                    "域名解析失败",
                    code="DNS_FAILED",
                    stage="dns",
                    retryable=True,
                    detail=str(exc),
                ) from exc
            if not infos:
                raise SafeUrlError(
                    "域名解析失败", code="DNS_FAILED", stage="dns", retryable=True
                )
            resolved = []
            for family, _socktype, _proto, _canonname, sockaddr in infos:
                ip = sockaddr[0]
                try:
                    _blocked_ip(ip)
                except ValueError as exc:
                    raise SafeUrlError(
                        "无法解析目标 IP",
                        code="DNS_FAILED",
                        stage="dns",
                        detail=str(exc),
                    ) from exc
                resolved.append((family, ip))
            # Reject mixed public/private answers so a rebinding DNS server
            # cannot hide a forbidden address behind a public first answer.
            if any(_blocked_ip(ip) for _family, ip in resolved):
                raise SafeUrlError(
                    "禁止访问内网或保留地址", code="URL_BLOCKED", stage="validate"
                )

        family, ip = resolved[0]
        return DownloadTarget(
            url=url,
            scheme=scheme,
            hostname=hostname,
            port=port,
            path=path,
            ip=ip,
            family=family,
        )

    @staticmethod
    def _host_header(target: DownloadTarget) -> str:
        host = f"[{target.hostname}]" if ":" in target.hostname else target.hostname
        default_port = 443 if target.scheme == "https" else 80
        return host if target.port == default_port else f"{host}:{target.port}"

    def _read_response(
        self,
        response: http.client.HTTPResponse,
        deadline: float,
        sock: socket.socket | None,
    ) -> bytes:
        content_length = response.getheader("Content-Length")
        if content_length is not None:
            try:
                declared = int(content_length)
            except ValueError as exc:
                raise SafeUrlError(
                    "响应的 Content-Length 无效",
                    code="FETCH_FAILED",
                    stage="fetch",
                    detail=str(exc),
                ) from exc
            if declared < 0:
                raise SafeUrlError(
                    "响应的 Content-Length 无效", code="FETCH_FAILED", stage="fetch"
                )
            if declared > self.max_bytes:
                raise SafeUrlError(
                    "URL 响应超过大小限制",
                    code="RESPONSE_TOO_LARGE",
                    stage="fetch",
                )

        content_encoding = (
            response.getheader("Content-Encoding", "identity").strip().lower()
        )
        decompressor = _decompressor_for(content_encoding)
        max_bytes = self.max_bytes

        body = bytearray()
        raw_total = 0
        while True:
            remaining_time = deadline - time.monotonic()
            if remaining_time <= 0:
                raise SafeUrlError(
                    "URL 下载超时",
                    code="FETCH_TIMEOUT",
                    stage="fetch",
                    retryable=True,
                )
            if sock is not None:
                try:
                    sock.settimeout(min(self.read_timeout, remaining_time))
                except OSError:
                    # A fake/in-memory socket or an already-detached socket:
                    # keep reading through the response wrapper instead.
                    sock = None
            try:
                chunk = response.read1(64 * 1024)
            except Exception as exc:
                timed_out = isinstance(exc, (TimeoutError, socket.timeout))
                raise SafeUrlError(
                    "URL 下载超时" if timed_out else "URL 下载失败，请检查网络后重试",
                    code="FETCH_TIMEOUT" if timed_out else "FETCH_FAILED",
                    stage="fetch",
                    retryable=True,
                    detail=str(exc),
                ) from exc
            if not chunk:
                break
            raw_total += len(chunk)
            if raw_total > max_bytes:
                raise SafeUrlError(
                    "URL 响应超过大小限制",
                    code="RESPONSE_TOO_LARGE",
                    stage="fetch",
                )
            if decompressor is None:
                out = chunk
            else:
                try:
                    out = decompressor.decompress(
                        chunk, max_bytes - len(body) + 1
                    )
                except zlib.error as exc:
                    raise SafeUrlError(
                        "URL 响应解压失败",
                        code="PARSE_FAILED",
                        stage="fetch",
                        detail=str(exc),
                    ) from exc
            body.extend(out)
            if len(body) > max_bytes:
                raise SafeUrlError(
                    "URL 响应超过大小限制",
                    code="RESPONSE_TOO_LARGE",
                    stage="fetch",
                )

        if decompressor is not None:
            try:
                tail = decompressor.flush(max_bytes - len(body) + 1)
            except zlib.error as exc:
                raise SafeUrlError(
                    "URL 响应解压失败",
                    code="PARSE_FAILED",
                    stage="fetch",
                    detail=str(exc),
                ) from exc
            body.extend(tail)
            if len(body) > max_bytes:
                raise SafeUrlError(
                    "URL 响应超过大小限制",
                    code="RESPONSE_TOO_LARGE",
                    stage="fetch",
                )
            if not decompressor.eof:
                raise SafeUrlError(
                    "URL 响应压缩数据不完整",
                    code="PARSE_FAILED",
                    stage="fetch",
                )
        return bytes(body)

    @staticmethod
    def _http_error(status: int) -> SafeUrlError:
        messages = {
            401: "目标网站需要身份验证（HTTP 401）",
            403: "目标网站拒绝了访问（HTTP 403）",
            404: "目标页面不存在（HTTP 404）",
            429: "目标网站请求过于频繁（HTTP 429）",
        }
        code = f"HTTP_{status}" if status in (401, 403, 404, 429) else "HTTP_ERROR"
        message = messages.get(status, f"目标网站返回 HTTP 错误（HTTP {status}）")
        return SafeUrlError(
            message,
            code=code,
            stage="fetch",
            http_status=status,
            retryable=status == 429 or 500 <= status < 600,
        )

    def _download_hop(
        self, target: DownloadTarget, deadline: float
    ) -> tuple[str | None, DownloadedResource | None, bool]:
        """Fetch a single validated hop.

        Returns ``(redirect_url, resource, retryable)``. When the hop fails a
        :class:`SafeUrlError` is raised, with ``retryable`` also available on
        the exception itself.
        """
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise SafeUrlError(
                "URL 下载超时",
                code="FETCH_TIMEOUT",
                stage="fetch",
                retryable=True,
            )
        timeout = min(self.connect_timeout, remaining)
        connection_type = (
            _PinnedHTTPSConnection
            if target.scheme == "https"
            else _PinnedHTTPConnection
        )
        connection = connection_type(target, timeout)
        response = None
        # Defer HTTPConnection.close() until the body has been consumed; see
        # _DeferredCloseMixin for why this matters on Connection: close.
        try:
            connection._defer_close = True
        except Exception:
            pass
        try:
            try:
                connection.request(
                    "GET",
                    target.path,
                    headers={
                        "Host": self._host_header(target),
                        "User-Agent": (
                            "Mozilla/5.0 (compatible; MarkItDown/1.0; "
                            "+https://github.com/microsoft/markitdown)"
                        ),
                        "Accept": (
                            "text/markdown, text/html;q=0.9, "
                            "application/xhtml+xml;q=0.8, text/plain;q=0.7, */*;q=0.1"
                        ),
                        "Accept-Encoding": "gzip, deflate",
                        "Connection": "close",
                    },
                )
                response = connection.getresponse()
                if response.status in {301, 302, 303, 307, 308}:
                    location = response.getheader("Location")
                    if not location:
                        raise SafeUrlError(
                            "重定向缺少 Location",
                            code="FETCH_FAILED",
                            stage="redirect",
                            http_status=response.status,
                        )
                    return urljoin(target.url, location), None, False
                if response.status < 200 or response.status >= 300:
                    raise self._http_error(response.status)
                sock = getattr(getattr(response.fp, "raw", None), "_sock", None)
                body = self._read_response(response, deadline, sock)
                headers = {key.lower(): value for key, value in response.getheaders()}
                return (
                    None,
                    DownloadedResource(
                        content=body, final_url=target.url, headers=headers
                    ),
                    False,
                )
            except SafeUrlError:
                raise
            except (OSError, http.client.HTTPException, ssl.SSLError) as exc:
                timed_out = isinstance(exc, (TimeoutError, socket.timeout))
                raise SafeUrlError(
                    "URL 下载超时" if timed_out else "URL 下载失败，请检查网络后重试",
                    code="FETCH_TIMEOUT" if timed_out else "FETCH_FAILED",
                    stage="fetch",
                    retryable=True,
                    detail=str(exc),
                ) from exc
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
            try:
                connection._defer_close = False
            except Exception:
                pass
            connection.close()

    def download(self, url: str) -> DownloadedResource:
        deadline = time.monotonic() + self.total_timeout
        current = url
        for _hop in range(self.max_redirects + 1):
            target = self.validate_target(current)
            redirect_url = None
            resource = None
            for attempt in range(self.max_retries + 1):
                try:
                    redirect_url, resource, _ = self._download_hop(target, deadline)
                    break
                except SafeUrlError as exc:
                    if (
                        exc.retryable
                        and exc.http_status is None
                        and attempt < self.max_retries
                        and deadline - time.monotonic() > 0
                    ):
                        continue
                    raise
            if redirect_url is not None:
                current = redirect_url
                continue
            assert resource is not None
            return resource
        raise SafeUrlError(
            "URL 重定向次数过多", code="FETCH_FAILED", stage="redirect"
        )
