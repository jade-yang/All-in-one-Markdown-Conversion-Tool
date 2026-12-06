"""Bounded input and parser resource limits for document conversion."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import BinaryIO

from ._exceptions import ResourceLimitExceeded


def _positive_int_env(name: str, default: int) -> int:
    value = int(os.getenv(name, str(default)))
    if value <= 0:
        raise ValueError(f"{name} must be positive")
    return value


@dataclass(frozen=True)
class ParserLimits:
    max_input_bytes: int = 100 * 1024 * 1024
    max_output_bytes: int = 100 * 1024 * 1024
    max_html_bytes: int = 20 * 1024 * 1024
    max_xml_bytes: int = 20 * 1024 * 1024
    max_json_bytes: int = 20 * 1024 * 1024
    max_csv_bytes: int = 20 * 1024 * 1024
    max_csv_rows: int = 100_000
    max_csv_columns: int = 1_000
    max_pdf_pages: int = 5_000
    max_feed_entries: int = 100_000
    max_notebook_cells: int = 100_000

    @classmethod
    def from_env(cls) -> "ParserLimits":
        mb = 1024 * 1024
        return cls(
            max_input_bytes=_positive_int_env("MARKITDOWN_MAX_INPUT_MB", 100) * mb,
            max_output_bytes=_positive_int_env("MARKITDOWN_MAX_OUTPUT_MB", 100) * mb,
            max_html_bytes=_positive_int_env("MARKITDOWN_MAX_HTML_MB", 20) * mb,
            max_xml_bytes=_positive_int_env("MARKITDOWN_MAX_XML_MB", 20) * mb,
            max_json_bytes=_positive_int_env("MARKITDOWN_MAX_JSON_MB", 20) * mb,
            max_csv_bytes=_positive_int_env("MARKITDOWN_MAX_CSV_MB", 20) * mb,
            max_csv_rows=_positive_int_env("MARKITDOWN_MAX_CSV_ROWS", 100_000),
            max_csv_columns=_positive_int_env("MARKITDOWN_MAX_CSV_COLUMNS", 1_000),
            max_pdf_pages=_positive_int_env("MARKITDOWN_MAX_PDF_PAGES", 5_000),
            max_feed_entries=_positive_int_env("MARKITDOWN_MAX_FEED_ENTRIES", 100_000),
            max_notebook_cells=_positive_int_env(
                "MARKITDOWN_MAX_NOTEBOOK_CELLS", 100_000
            ),
        )


def read_stream_limited(
    stream: BinaryIO, max_bytes: int, *, chunk_size: int = 64 * 1024
) -> bytes:
    """Read at most max_bytes without trusting Content-Length or stream metadata."""
    data = bytearray()
    while True:
        chunk = stream.read(min(chunk_size, max_bytes - len(data) + 1))
        if not chunk:
            return bytes(data)
        data.extend(chunk)
        if len(data) > max_bytes:
            raise ResourceLimitExceeded("输入超过大小限制")


def ensure_output_limit(text: str, max_bytes: int) -> None:
    if len(text.encode("utf-8")) > max_bytes:
        raise ResourceLimitExceeded("转换结果超过大小限制")
