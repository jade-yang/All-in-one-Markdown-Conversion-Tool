"""Shared resource limits for ZIP-based document formats."""

from __future__ import annotations

import os
import zipfile
from dataclasses import dataclass

from ._exceptions import ArchiveLimitExceeded


@dataclass(frozen=True)
class ArchiveLimits:
    max_entries: int = 5_000
    max_total_uncompressed_bytes: int = 256 * 1024 * 1024
    max_entry_bytes: int = 64 * 1024 * 1024
    max_compression_ratio: float = 200.0
    max_depth: int = 5

    @classmethod
    def from_env(cls) -> "ArchiveLimits":
        return cls(
            max_entries=int(os.getenv("MARKITDOWN_MAX_ARCHIVE_ENTRIES", "5000")),
            max_total_uncompressed_bytes=int(
                os.getenv("MARKITDOWN_MAX_ARCHIVE_UNCOMPRESSED_MB", "256")
            )
            * 1024
            * 1024,
            max_entry_bytes=int(os.getenv("MARKITDOWN_MAX_ARCHIVE_ENTRY_MB", "64"))
            * 1024
            * 1024,
            max_compression_ratio=float(
                os.getenv("MARKITDOWN_MAX_ARCHIVE_COMPRESSION_RATIO", "200")
            ),
            max_depth=int(os.getenv("MARKITDOWN_MAX_ARCHIVE_DEPTH", "5")),
        )


class ArchiveBudget:
    def __init__(self, limits: ArchiveLimits):
        self.limits = limits
        self.entries = 0
        self.uncompressed_bytes = 0

    def consume_archive(self, infos: list[zipfile.ZipInfo], depth: int) -> None:
        if depth > self.limits.max_depth:
            raise ArchiveLimitExceeded("归档嵌套深度超过限制")
        if self.entries + len(infos) > self.limits.max_entries:
            raise ArchiveLimitExceeded("归档条目数超过限制")

        total = sum(info.file_size for info in infos)
        if self.uncompressed_bytes + total > self.limits.max_total_uncompressed_bytes:
            raise ArchiveLimitExceeded("归档解压总大小超过限制")

        for info in infos:
            if info.file_size > self.limits.max_entry_bytes:
                raise ArchiveLimitExceeded("归档单个条目解压后过大")
            if info.file_size > 0 and info.compress_size > 0:
                ratio = info.file_size / info.compress_size
                if ratio > self.limits.max_compression_ratio:
                    raise ArchiveLimitExceeded("归档压缩比超过限制")

        self.entries += len(infos)
        self.uncompressed_bytes += total


def validate_zip(
    archive: zipfile.ZipFile, budget: ArchiveBudget, depth: int
) -> None:
    budget.consume_archive(archive.infolist(), depth)


def read_zip_member(
    archive: zipfile.ZipFile, info: zipfile.ZipInfo, max_bytes: int
) -> bytes:
    """Read one member without allowing a dishonest/oversized stream to grow memory."""
    with archive.open(info) as member:
        data = bytearray()
        while True:
            chunk = member.read(min(64 * 1024, max_bytes - len(data) + 1))
            if not chunk:
                break
            data.extend(chunk)
            if len(data) > max_bytes:
                raise ArchiveLimitExceeded("归档单个条目解压后过大")
    return bytes(data)
