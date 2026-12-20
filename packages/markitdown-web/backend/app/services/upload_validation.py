"""Bounded content validation for uploaded files."""

from __future__ import annotations

import codecs
import zipfile
from pathlib import Path

TEXT_EXTENSIONS = {
    ".txt",
    ".md",
    ".json",
    ".jsonl",
    ".html",
    ".htm",
    ".csv",
    ".ipynb",
    ".rss",
}
ZIP_EXTENSIONS = {".docx", ".xlsx", ".pptx", ".epub", ".zip"}


class UploadValidationError(ValueError):
    """Raised when file bytes do not match the declared extension."""


def _reject(message: str) -> None:
    raise UploadValidationError(message)


def _validate_text(path: Path) -> None:
    with path.open("rb") as handle:
        prefix = handle.read(4)
        if prefix.startswith((b"\xff\xfe", b"\xfe\xff")):
            encoding = "utf-16"
        else:
            encoding = "utf-8-sig"
        handle.seek(0)
        decoder = codecs.getincrementaldecoder(encoding)()
        seen_content = False
        while True:
            chunk = handle.read(64 * 1024)
            if not chunk:
                break
            try:
                text = decoder.decode(chunk)
            except UnicodeDecodeError:
                _reject("文本文件内容不是有效的 UTF-8/UTF-16")
            if "\x00" in text:
                _reject("文本文件包含不允许的空字节")
            if text.strip():
                seen_content = True
        try:
            tail = decoder.decode(b"", final=True)
        except UnicodeDecodeError:
            _reject("文本文件编码不完整")
        if "\x00" in tail or not (seen_content or tail.strip()):
            _reject("文本文件不能为空或包含空字节")


def _validate_zip(path: Path, extension: str) -> None:
    if not zipfile.is_zipfile(path):
        _reject("文件内容不是有效的 ZIP 容器")
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            if len(entries) > 10000:
                _reject("归档条目过多")
            names = {entry.filename for entry in entries}
            if extension in {".docx", ".xlsx", ".pptx"}:
                if "[Content_Types].xml" not in names:
                    _reject("Office 容器缺少 [Content_Types].xml")
                required_prefix = {".docx": "word/", ".xlsx": "xl/", ".pptx": "ppt/"}[
                    extension
                ]
                if not any(name.startswith(required_prefix) for name in names):
                    _reject("Office 容器内容与扩展名不匹配")
            elif extension == ".epub":
                try:
                    mimetype = archive.read("mimetype").decode("ascii")
                except (
                    KeyError,
                    UnicodeDecodeError,
                    RuntimeError,
                    NotImplementedError,
                ):
                    _reject("EPUB 容器缺少有效的 mimetype 文件")
                if mimetype != "application/epub+zip":
                    _reject("EPUB mimetype 不正确")
    except (zipfile.BadZipFile, OSError):
        _reject("文件内容不是有效的 ZIP 容器")


def validate_upload_content(path: Path, extension: str) -> None:
    extension = extension.lower()
    with path.open("rb") as handle:
        header = handle.read(32)
    if not header:
        _reject("不能上传空文件")

    if extension == ".pdf":
        if not header.startswith(b"%PDF-"):
            _reject("PDF 文件头无效")
    elif extension in ZIP_EXTENSIONS:
        _validate_zip(path, extension)
    elif extension in {".xls", ".msg"}:
        if not header.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
            _reject("OLE 文件头无效")
    elif extension == ".png":
        if not header.startswith(b"\x89PNG\r\n\x1a\n"):
            _reject("PNG 文件头无效")
    elif extension in {".jpg", ".jpeg"}:
        if not header.startswith(b"\xff\xd8\xff"):
            _reject("JPEG 文件头无效")
    elif extension == ".wav":
        if len(header) < 12 or header[:4] != b"RIFF" or header[8:12] != b"WAVE":
            _reject("WAV 文件头无效")
    elif extension == ".mp3":
        if not header.startswith(b"ID3") and not (
            len(header) >= 2 and header[0] == 0xFF and header[1] & 0xE0 == 0xE0
        ):
            _reject("MP3 文件头无效")
    elif extension in {".m4a", ".mp4"}:
        if len(header) < 12 or header[4:8] != b"ftyp":
            _reject("MP4/M4A 文件头无效")
    elif extension in TEXT_EXTENSIONS:
        _validate_text(path)
    else:
        _reject("不支持的文件扩展名")
