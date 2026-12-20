"""SSRF-safe HTTP downloads with per-hop validation and DNS pinning."""

from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
import time
from dataclasses import dataclass
from typing import Mapping
from urllib.parse import urljoin, urlsplit


class SafeUrlError(ValueError):
    """Raised when a URL violates the outbound download policy."""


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
        raise SafeUrlError("URL 无效或过长")
    try:
        parsed = urlsplit(url)
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError as exc:
        raise SafeUrlError("URL 格式无效") from exc
    if parsed.scheme not in ("http", "https"):
        raise SafeUrlError("仅支持 http/https 协议")
    if not parsed.hostname:
        raise SafeUrlError("URL 缺少主机名")
    if parsed.username is not None or parsed.password is not None:
        raise SafeUrlError("URL 不允许包含凭据")
    if port not in allowed_ports:
        raise SafeUrlError("目标端口被禁止访问")
    hostname = parsed.hostname.rstrip(".")
    if not hostname:
        raise SafeUrlError("URL 缺少主机名")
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


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, target: DownloadTarget, timeout: float):
        super().__init__(target.hostname, target.port, timeout=timeout)
        self._target = target

    def connect(self) -> None:
        self.sock = _connect_pinned(self._target, self.timeout)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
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
    ):
        self.max_bytes = max_bytes
        self.allowed_ports = set(allowed_ports)
        self.connect_timeout = connect_timeout
        self.read_timeout = read_timeout
        self.total_timeout = total_timeout
        self.max_redirects = max_redirects
        self.max_url_length = max_url_length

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
                raise SafeUrlError("禁止访问内网或保留地址")
            family = socket.AF_INET if literal_ip.version == 4 else socket.AF_INET6
            resolved = [(family, str(literal_ip))]
        else:
            try:
                infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
            except socket.gaierror as exc:
                raise SafeUrlError("域名解析失败") from exc
            if not infos:
                raise SafeUrlError("域名解析失败")
            resolved = []
            for family, _socktype, _proto, _canonname, sockaddr in infos:
                ip = sockaddr[0]
                try:
                    _blocked_ip(ip)
                except ValueError as exc:
                    raise SafeUrlError("无法解析目标 IP") from exc
                resolved.append((family, ip))
            # Reject mixed public/private answers so a rebinding DNS server
            # cannot hide a forbidden address behind a public first answer.
            if any(_blocked_ip(ip) for _family, ip in resolved):
                raise SafeUrlError("禁止访问内网或保留地址")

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
                raise SafeUrlError("响应的 Content-Length 无效") from exc
            if declared < 0:
                raise SafeUrlError("响应的 Content-Length 无效")
            if declared > self.max_bytes:
                raise SafeUrlError("URL 响应超过大小限制")

        content_encoding = (
            response.getheader("Content-Encoding", "identity").strip().lower()
        )
        if content_encoding not in ("", "identity"):
            raise SafeUrlError("不接受压缩编码的 URL 响应")

        body = bytearray()
        while True:
            remaining_time = deadline - time.monotonic()
            if remaining_time <= 0:
                raise SafeUrlError("URL 下载超时")
            if sock is not None:
                sock.settimeout(min(self.read_timeout, remaining_time))
            chunk = response.read1(64 * 1024)
            if not chunk:
                break
            body.extend(chunk)
            if len(body) > self.max_bytes:
                raise SafeUrlError("URL 响应超过大小限制")
        return bytes(body)

    def download(self, url: str) -> DownloadedResource:
        deadline = time.monotonic() + self.total_timeout
        current = url
        for _hop in range(self.max_redirects + 1):
            target = self.validate_target(current)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise SafeUrlError("URL 下载超时")
            timeout = min(self.connect_timeout, remaining)
            connection_type = (
                _PinnedHTTPSConnection
                if target.scheme == "https"
                else _PinnedHTTPConnection
            )
            connection = connection_type(target, timeout)
            try:
                connection.request(
                    "GET",
                    target.path,
                    headers={
                        "Host": self._host_header(target),
                        "User-Agent": "MarkItDown-SafeDownloader/1.0",
                        "Accept": "text/markdown, text/html;q=0.9, text/plain;q=0.8, */*;q=0.1",
                        "Accept-Encoding": "identity",
                        "Connection": "close",
                    },
                )
                response = connection.getresponse()
                if response.status in {301, 302, 303, 307, 308}:
                    location = response.getheader("Location")
                    if not location:
                        raise SafeUrlError("重定向缺少 Location")
                    current = urljoin(target.url, location)
                    continue
                if response.status < 200 or response.status >= 300:
                    raise SafeUrlError(f"URL 返回 HTTP {response.status}")
                sock = getattr(getattr(response.fp, "raw", None), "_sock", None)
                body = self._read_response(response, deadline, sock)
                headers = {key.lower(): value for key, value in response.getheaders()}
                return DownloadedResource(
                    content=body, final_url=target.url, headers=headers
                )
            except SafeUrlError:
                raise
            except (OSError, http.client.HTTPException, ssl.SSLError) as exc:
                raise SafeUrlError(f"URL 下载失败: {exc}") from exc
            finally:
                connection.close()
        raise SafeUrlError("URL 重定向次数过多")
