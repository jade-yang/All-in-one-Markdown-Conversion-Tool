"""
MarkItDown Web Backend — Configuration
"""

import os
from pathlib import Path
from urllib.parse import urlsplit

BASE_DIR = Path(__file__).resolve().parent.parent


def _positive_int_env(name: str, default: int) -> int:
    value = int(os.getenv(name, str(default)))
    if value <= 0:
        raise ValueError(f"{name} must be positive")
    return value


def _bounded_int_env(name: str, default: int, minimum: int, maximum: int) -> int:
    value = int(os.getenv(name, str(default)))
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}")
    return value


def _positive_float_env(name: str, default: float) -> float:
    value = float(os.getenv(name, str(default)))
    if value <= 0:
        raise ValueError(f"{name} must be positive")
    return value


def _bool_env(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in ("true", "1", "yes", "on")


def _csv_env(name: str, default: str) -> tuple[str, ...]:
    return tuple(
        item.strip() for item in os.getenv(name, default).split(",") if item.strip()
    )


def _origins_env(name: str, default: str = "") -> tuple[str, ...]:
    origins = []
    for item in _csv_env(name, default):
        parsed = urlsplit(item)
        if (
            item == "*"
            or parsed.scheme not in ("http", "https")
            or not parsed.netloc
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in ("", "/")
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError(f"{name} must contain exact http/https origins")
        origins.append(item.rstrip("/"))
    return tuple(origins)


STORAGE_DIR = Path(os.getenv("STORAGE_DIR", BASE_DIR / "storage"))
UPLOAD_DIR = STORAGE_DIR / "uploads"
RESULTS_DIR = STORAGE_DIR / "results"

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

MAX_FILE_SIZE_MB = _positive_int_env("MAX_FILE_SIZE_MB", 50)
MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024
MAX_URL_RESPONSE_MB = _positive_int_env("MAX_URL_RESPONSE_MB", 50)
MAX_URL_RESPONSE_BYTES = MAX_URL_RESPONSE_MB * 1024 * 1024
UPLOAD_CHUNK_SIZE = _positive_int_env("UPLOAD_CHUNK_SIZE", 1024 * 1024)

URL_ALLOWED_PORTS = {
    int(port)
    for port in os.getenv("URL_ALLOWED_PORTS", "80,443").split(",")
    if port.strip()
}
URL_CONNECT_TIMEOUT_SECONDS = _positive_float_env("URL_CONNECT_TIMEOUT_SECONDS", 10)
URL_READ_TIMEOUT_SECONDS = _positive_float_env("URL_READ_TIMEOUT_SECONDS", 15)
URL_TOTAL_TIMEOUT_SECONDS = _positive_float_env("URL_TOTAL_TIMEOUT_SECONDS", 60)
URL_MAX_REDIRECTS = int(os.getenv("URL_MAX_REDIRECTS", "5"))
CONVERSION_TIMEOUT_SECONDS = _positive_float_env("CONVERSION_TIMEOUT_SECONDS", 300)
CONVERSION_OUTPUT_MAX_MB = _positive_int_env("CONVERSION_OUTPUT_MAX_MB", 100)
CONVERSION_WORKER_URL = os.getenv(
    "CONVERSION_WORKER_URL", "http://127.0.0.1:8001"
).rstrip("/")
CONVERSION_WORKER_SECRET = os.getenv("CONVERSION_WORKER_SECRET", "")
CONVERSION_WORKER_TIMEOUT_SECONDS = _positive_float_env(
    "CONVERSION_WORKER_TIMEOUT_SECONDS", CONVERSION_TIMEOUT_SECONDS + 30
)
WORKER_MAX_CONCURRENCY = _positive_int_env("WORKER_MAX_CONCURRENCY", 2)

DOCS_ENABLED = _bool_env("DOCS_ENABLED", False)
APP_ENV = os.getenv("APP_ENV", "production").strip().lower() or "production"
REGISTRATION_ENABLED = _bool_env("REGISTRATION_ENABLED", True)
AUTH_SESSION_TTL_DAYS = _positive_int_env("AUTH_SESSION_TTL_DAYS", 30)
AUTH_COOKIE_NAME = "markitdown_session"
AUTH_HASH_MAX_CONCURRENCY = _bounded_int_env("AUTH_HASH_MAX_CONCURRENCY", 2, 1, 8)
AUTH_HASH_MAX_QUEUE = _positive_int_env("AUTH_HASH_MAX_QUEUE", 8)
AUTH_HASH_WAIT_TIMEOUT_SECONDS = _positive_float_env(
    "AUTH_HASH_WAIT_TIMEOUT_SECONDS", 5.0
)
AUTH_HASH_RETRY_AFTER_SECONDS = _positive_float_env(
    "AUTH_HASH_RETRY_AFTER_SECONDS", 2.0
)
AUTH_MAX_FAILED_LOGINS = _positive_int_env("AUTH_MAX_FAILED_LOGINS", 5)
AUTH_FAILURE_WINDOW_SECONDS = _positive_int_env("AUTH_FAILURE_WINDOW_SECONDS", 900)
AUTH_LOCKOUT_BASE_SECONDS = _positive_int_env("AUTH_LOCKOUT_BASE_SECONDS", 60)
AUTH_LOCKOUT_MAX_SECONDS = _positive_int_env("AUTH_LOCKOUT_MAX_SECONDS", 900)
AUTH_IP_WINDOW_SECONDS = _positive_int_env("AUTH_IP_WINDOW_SECONDS", 900)
AUTH_LOGIN_IP_LIMIT = _positive_int_env("AUTH_LOGIN_IP_LIMIT", 30)
AUTH_REGISTER_IP_LIMIT = _positive_int_env("AUTH_REGISTER_IP_LIMIT", 10)

# Same-origin deployments need no CORS allowlist. Cross-origin clients must be
# opted in explicitly with exact origins; wildcards and credentials in URLs are
# rejected at startup.
CORS_ALLOWED_ORIGINS = _origins_env("CORS_ALLOWED_ORIGINS", "")

PRODUCTION_WS_ORIGINS = ("https://markdown.906100.xyz",)
DEVELOPMENT_WS_ORIGINS = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:8080",
    "http://127.0.0.1:8080",
    "http://localhost:9090",
    "http://127.0.0.1:9090",
)
_DEVELOPMENT_ENV_NAMES = frozenset({"development", "dev", "local", "test", "testing"})


def _ws_origins_default(app_env: str) -> str:
    origins = PRODUCTION_WS_ORIGINS
    if app_env.strip().lower() in _DEVELOPMENT_ENV_NAMES:
        origins = origins + DEVELOPMENT_WS_ORIGINS
    return ",".join(origins)


# Production defaults never include localhost/dev origins; local development or
# tests opt in by setting APP_ENV=development (or an explicit allowlist).
WS_ALLOWED_ORIGINS = _origins_env("WS_ALLOWED_ORIGINS", _ws_origins_default(APP_ENV))
WS_MAX_CONNECTIONS_PER_OWNER = _positive_int_env("WS_MAX_CONNECTIONS_PER_OWNER", 5)
WS_MAX_CONNECTIONS_PER_USER = _positive_int_env("WS_MAX_CONNECTIONS_PER_USER", 5)
WS_MAX_CONNECTIONS_PER_IP = _positive_int_env("WS_MAX_CONNECTIONS_PER_IP", 20)
WS_MAX_MESSAGE_BYTES = _positive_int_env("WS_MAX_MESSAGE_BYTES", 4096)
WS_IDLE_TIMEOUT_SECONDS = _positive_float_env("WS_IDLE_TIMEOUT_SECONDS", 90)
WS_SEND_TIMEOUT_SECONDS = _positive_float_env("WS_SEND_TIMEOUT_SECONDS", 5)

# Only this many characters of a result are persisted in the database.
RESULT_PREVIEW_LIMIT = _positive_int_env("RESULT_PREVIEW_LIMIT", 100000)
RESULT_SLICE_MAX_CHARS = _positive_int_env("RESULT_SLICE_MAX_CHARS", 1_000_000)
RESULT_TTL_HOURS = _positive_int_env("RESULT_TTL_HOURS", 24)
UPLOAD_TTL_HOURS = _positive_int_env("UPLOAD_TTL_HOURS", 1)
STALE_TASK_HOURS = _positive_int_env("STALE_TASK_HOURS", 6)
CLEANUP_INTERVAL_SECONDS = _positive_int_env("CLEANUP_INTERVAL_SECONDS", 3600)
RATE_LOG_RETENTION_DAYS = _positive_int_env("RATE_LOG_RETENTION_DAYS", 7)
RATE_LOG_MAX_ROWS = _positive_int_env("RATE_LOG_MAX_ROWS", 100000)

ALLOWED_EXTENSIONS = {
    ".pdf",
    ".docx",
    ".xlsx",
    ".xls",
    ".pptx",
    ".txt",
    ".md",
    ".json",
    ".jsonl",
    ".html",
    ".htm",
    ".csv",
    ".epub",
    ".ipynb",
    ".zip",
    ".msg",
    ".rss",
    ".jpg",
    ".jpeg",
    ".png",
    ".wav",
    ".mp3",
    ".m4a",
    ".mp4",
}

DATABASE_PATH = STORAGE_DIR / "db" / "markitdown.db"
