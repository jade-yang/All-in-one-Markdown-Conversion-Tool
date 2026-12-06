"""Consistent API error responses that do not expose internal exception details."""

from __future__ import annotations

import logging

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


def public_error_message(exc: Exception) -> str:
    """Return a bounded, user-safe description while keeping details in logs."""
    if isinstance(exc, ResourceLimitExceeded):
        return "输入或输出超过配置的资源限制"
    if isinstance(exc, ArchiveLimitExceeded):
        return "归档内容超过安全限制"
    if isinstance(exc, UnsupportedFormatException):
        return "不支持的文件内容或格式"
    if isinstance(exc, FileConversionException):
        return "文件转换失败，请检查文件是否损坏或格式是否受支持"
    if isinstance(exc, TimeoutError):
        return "转换超时，请缩小文件后重试"
    return "转换失败，请稍后重试"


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
