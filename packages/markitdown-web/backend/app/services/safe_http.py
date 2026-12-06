"""Backend configuration wrapper for the core SSRF-safe downloader."""

from markitdown._safe_http import (
    DownloadTarget,
    DownloadedResource,
    SafeHttpDownloader,
    SafeUrlError,
    validate_url_syntax as _validate_url_syntax_impl,
)

from ..config import (
    MAX_URL_RESPONSE_BYTES,
    URL_ALLOWED_PORTS,
    URL_CONNECT_TIMEOUT_SECONDS,
    URL_MAX_REDIRECTS,
    URL_READ_TIMEOUT_SECONDS,
    URL_TOTAL_TIMEOUT_SECONDS,
)

_downloader = SafeHttpDownloader(
    max_bytes=MAX_URL_RESPONSE_BYTES,
    allowed_ports=URL_ALLOWED_PORTS,
    connect_timeout=URL_CONNECT_TIMEOUT_SECONDS,
    read_timeout=URL_READ_TIMEOUT_SECONDS,
    total_timeout=URL_TOTAL_TIMEOUT_SECONDS,
    max_redirects=URL_MAX_REDIRECTS,
)


def validate_target(url: str) -> DownloadTarget:
    return _downloader.validate_target(url)


def validate_url_syntax(url: str) -> None:
    _validate_url_syntax_impl(
        url,
        max_url_length=_downloader.max_url_length,
        allowed_ports=_downloader.allowed_ports,
    )


def download_url(url: str) -> DownloadedResource:
    return _downloader.download(url)
