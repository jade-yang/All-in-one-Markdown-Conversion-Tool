import socket

import pytest

from markitdown import _safe_http as safe_http
from markitdown._safe_http import SafeHttpDownloader, SafeUrlError, validate_url_syntax


def _dns(*addresses):
    def fake_getaddrinfo(host, port, type):
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port))
            for address in addresses
        ]

    return fake_getaddrinfo


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "http://user:pass@example.com/",
        "http://example.com:22/",
        "http://127.0.0.1/",
        "http://169.254.169.254/latest/meta-data/",
    ],
)
def test_forbidden_urls_are_rejected(url, monkeypatch):
    monkeypatch.setattr(safe_http.socket, "getaddrinfo", _dns("93.184.216.34"))
    with pytest.raises(SafeUrlError):
        SafeHttpDownloader().validate_target(url)


def test_url_syntax_validation_does_not_perform_dns(monkeypatch):
    def fail_dns(*args, **kwargs):
        raise AssertionError("DNS must not run during request admission")

    monkeypatch.setattr(safe_http.socket, "getaddrinfo", fail_dns)
    scheme, hostname, port, path = validate_url_syntax("http://example.com/path?q=1")
    assert (scheme, hostname, port, path) == (
        "http",
        "example.com",
        80,
        "/path?q=1",
    )


def test_mixed_public_and_private_dns_answers_are_rejected(monkeypatch):
    monkeypatch.setattr(
        safe_http.socket, "getaddrinfo", _dns("93.184.216.34", "127.0.0.1")
    )
    with pytest.raises(SafeUrlError):
        SafeHttpDownloader().validate_target("http://example.com/")


def test_dns_result_is_pinned_for_connection(monkeypatch):
    monkeypatch.setattr(safe_http.socket, "getaddrinfo", _dns("93.184.216.34"))
    target = SafeHttpDownloader().validate_target("http://example.com/path")
    connected = []

    class FakeSocket:
        def settimeout(self, value):
            pass

        def connect(self, address):
            connected.append(address)

        def close(self):
            pass

    monkeypatch.setattr(safe_http.socket, "socket", lambda family, type: FakeSocket())
    safe_http._connect_pinned(target, 1)
    assert connected == [("93.184.216.34", 80)]


class FakeResponse:
    def __init__(self, status=200, headers=None, chunks=None):
        self.status = status
        self.headers = headers or {}
        self.chunks = chunks or [b""]
        self.fp = None

    def getheader(self, name, default=None):
        return self.headers.get(name.lower(), default)

    def getheaders(self):
        return list(self.headers.items())

    def read1(self, size):
        return self.chunks.pop(0) if self.chunks else b""


class FakeConnection:
    targets = []
    responses = []

    def __init__(self, target, timeout):
        self.target = target
        self.targets.append(target)
        self.response = self.responses.pop(0)

    def request(self, method, path, headers):
        self.last_request = (method, path, headers)

    def getresponse(self):
        return self.response

    def close(self):
        pass


def test_redirect_to_private_address_is_rejected_before_second_connection(monkeypatch):
    monkeypatch.setattr(safe_http.socket, "getaddrinfo", _dns("93.184.216.34"))
    FakeConnection.targets = []
    FakeConnection.responses = [
        FakeResponse(302, {"location": "http://127.0.0.1/secret"})
    ]
    monkeypatch.setattr(safe_http, "_PinnedHTTPConnection", FakeConnection)
    with pytest.raises(SafeUrlError):
        SafeHttpDownloader().download("http://example.com/")
    assert len(FakeConnection.targets) == 1


def test_response_size_limit_is_enforced_while_streaming(monkeypatch):
    monkeypatch.setattr(safe_http.socket, "getaddrinfo", _dns("93.184.216.34"))
    FakeConnection.targets = []
    FakeConnection.responses = [FakeResponse(chunks=[b"123", b"45"])]
    monkeypatch.setattr(safe_http, "_PinnedHTTPConnection", FakeConnection)
    with pytest.raises(SafeUrlError, match="大小限制"):
        SafeHttpDownloader(max_bytes=4).download("http://example.com/")


def test_content_length_over_limit_is_rejected_without_read(monkeypatch):
    monkeypatch.setattr(safe_http.socket, "getaddrinfo", _dns("93.184.216.34"))
    FakeConnection.targets = []
    FakeConnection.responses = [
        FakeResponse(headers={"content-length": "10"}, chunks=[b"1234567890"])
    ]
    monkeypatch.setattr(safe_http, "_PinnedHTTPConnection", FakeConnection)
    with pytest.raises(SafeUrlError, match="大小限制"):
        SafeHttpDownloader(max_bytes=4).download("http://example.com/")
