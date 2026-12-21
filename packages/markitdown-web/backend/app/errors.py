"""Consistent API error responses that do not expose internal exception details."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from markitdown import (
    ArchiveLimitExceeded,
    FileConversionException,
    ResourceLimitExceeded,
    UnsupportedFormatException,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ErrorInfo:
    """User-safe error descriptor with stable machine-readable metadata."""

    code: str
    message: str
    stage: str = "convert"
    http_status: int | None = None
    retryable: bool = False

    def to_dict(self) -> dict:
        return {
            "error": self.message,
            "error_code": self.code,
            "error_stage": self.stage,
            "http_status": self.http_status,
            "retryable": self.retryable,
        }


class ConversionError(Exception):
    """User-safe conversion error carrying structured metadata for logs/UI."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "CONVERT_FAILED",
        stage: str = "convert",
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


class EmptyContentError(ConversionError):
    """Raised when conversion produced no usable text."""

    def __init__(
        self,
        message: str = "未能从内容中提取到有效文本，请确认文件或页面包含可读内容",
    ):
        super().__init__(message, code="EMPTY_CONTENT", stage="parse")


def _int_or_none(value) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def describe_error(exc: Exception) -> ErrorInfo:
    """Return a bounded, user-safe description while keeping details in logs."""
    if isinstance(exc, ConversionError):
        return ErrorInfo(
            code=str(getattr(exc, "code", "CONVERT_FAILED") or "CONVERT_FAILED"),
            message=getattr(exc, "message", None)
            or str(exc)
            or "转换失败，请稍后重试",
            stage=str(getattr(exc, "stage", "convert") or "convert"),
            http_status=_int_or_none(getattr(exc, "http_status", None)),
            retryable=bool(getattr(exc, "retryable", False)),
        )
    if isinstance(exc, ResourceLimitExceeded):
        return ErrorInfo(
            code="RESOURCE_LIMIT",
            message="输入或输出超过配置的资源限制",
            stage="convert",
        )
    if isinstance(exc, ArchiveLimitExceeded):
        return ErrorInfo(
            code="ARCHIVE_LIMIT", message="归档内容超过安全限制", stage="parse"
        )
    if isinstance(exc, UnsupportedFormatException):
        return ErrorInfo(
            code="UNSUPPORTED_TYPE", message="不支持的文件内容或格式", stage="detect"
        )
    if isinstance(exc, FileConversionException):
        return ErrorInfo(
            code="CONVERT_FAILED",
            message="文件转换失败，请检查文件是否损坏或格式是否受支持",
            stage="parse",
        )
    if isinstance(exc, TimeoutError):
        return ErrorInfo(
            code="CONVERSION_TIMEOUT",
            message="转换超时，请缩小文件后重试",
            stage="worker",
            retryable=True,
        )
    # Structured errors raised by other layers (e.g. SafeUrlError or the
    # worker client) expose code/stage attributes with a user-safe message.
    code = getattr(exc, "code", None)
    stage = getattr(exc, "stage", None)
    if isinstance(code, str) and code and isinstance(stage, str) and stage:
        message = getattr(exc, "message", None)
        if not isinstance(message, str) or not message:
            message = str(exc) or "转换失败，请稍后重试"
        return ErrorInfo(
            code=code,
            message=message,
            stage=stage,
            http_status=_int_or_none(getattr(exc, "http_status", None)),
            retryable=bool(getattr(exc, "retryable", False)),
        )
    return ErrorInfo(code="CONVERT_FAILED", message="转换失败，请稍后重试")


def public_error_message(exc: Exception) -> str:
    """Return a bounded, user-safe description while keeping details in logs."""
    return describe_error(exc).message


def _safe_validation_errors(exc: RequestValidationError) -> list[dict]:
    errors = []
    for error in exc.errors():
        errors.append(
            {
                "loc": list(error.get("loc", [])),
                "msg": error.get("msg", "无效的请求参数"),
                "type": error.get("type", "value_error"),
            }
        )
    return errors


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(RequestValidationError)
    async def request_validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": _safe_validation_errors(exc)},
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.error(
            "Unhandled API error method=%s path=%s error_type=%s",
            request.method,
            request.url.path,
            type(exc).__name__,
        )
        return JSONResponse(
            status_code=500,
            content={"detail": "内部服务器错误"},
        )
