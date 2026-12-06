import io
import zipfile

import pytest

from markitdown import ArchiveLimitExceeded, MarkItDown, StreamInfo
from markitdown._archive_utils import ArchiveLimits


def _zip_bytes(entries):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in entries:
            archive.writestr(name, content)
    buffer.seek(0)
    return buffer


def _convert_zip(entries, limits):
    return MarkItDown(archive_limits=limits).convert_stream(
        _zip_bytes(entries),
        stream_info=StreamInfo(extension=".zip", mimetype="application/zip"),
    )


def test_archive_entry_count_limit():
    limits = ArchiveLimits(max_entries=1)
    with pytest.raises(ArchiveLimitExceeded, match="条目数"):
        _convert_zip([("a.txt", "a"), ("b.txt", "b")], limits)


def test_archive_total_uncompressed_limit():
    limits = ArchiveLimits(max_total_uncompressed_bytes=4)
    with pytest.raises(ArchiveLimitExceeded, match="总大小"):
        _convert_zip([("a.txt", "12345")], limits)


def test_archive_single_entry_limit():
    limits = ArchiveLimits(max_entry_bytes=4)
    with pytest.raises(ArchiveLimitExceeded, match="单个条目"):
        _convert_zip([("a.txt", "12345")], limits)


def test_archive_compression_ratio_limit():
    limits = ArchiveLimits(max_compression_ratio=2.0)
    with pytest.raises(ArchiveLimitExceeded, match="压缩比"):
        _convert_zip([("a.txt", "A" * 10_000)], limits)


def test_nested_archive_depth_limit():
    inner = _zip_bytes([("secret.txt", "secret")]).getvalue()
    limits = ArchiveLimits(max_depth=0)
    with pytest.raises(ArchiveLimitExceeded, match="嵌套深度"):
        _convert_zip([("inner.zip", inner)], limits)


def test_normal_zip_still_converts():
    result = _convert_zip([("a.txt", "hello")], ArchiveLimits())
    assert "hello" in result.markdown
