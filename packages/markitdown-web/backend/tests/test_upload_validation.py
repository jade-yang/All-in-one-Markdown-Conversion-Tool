import io
import zipfile
from pathlib import Path

import pytest

from app.services.upload_validation import (
    UploadValidationError,
    validate_upload_content,
)


def _write(tmp_path: Path, name: str, data: bytes) -> Path:
    path = tmp_path / name
    path.write_bytes(data)
    return path


def _zip_bytes(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("sample.pdf", b"%PDF-1.7\n"),
        ("sample.png", b"\x89PNG\r\n\x1a\nrest"),
        ("sample.jpg", b"\xff\xd8\xff\xe0rest"),
        ("sample.wav", b"RIFF\x04\x00\x00\x00WAVErest"),
        ("sample.mp3", b"ID3\x04\x00\x00rest"),
        ("sample.mp4", b"\x00\x00\x00\x18ftypisomrest"),
        ("sample.txt", "hello 世界".encode()),
        ("sample.md", b"# Markdown\n"),
        ("sample.csv", b"a,b\n1,2\n"),
    ],
)
def test_valid_signatures_are_accepted(tmp_path, name, data):
    validate_upload_content(_write(tmp_path, name, data), Path(name).suffix)


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("empty.txt", b""),
        ("fake.pdf", b"not a pdf"),
        ("fake.png", b"not a png"),
        ("fake.wav", b"RIFFxxxxNOPE"),
        ("fake.mp4", b"xxxxftyp"),
        ("binary.txt", b"hello\x00world"),
        ("invalid.txt", b"\xff\xfe\xff"),
    ],
)
def test_invalid_or_mismatched_content_is_rejected(tmp_path, name, data):
    with pytest.raises(UploadValidationError):
        validate_upload_content(_write(tmp_path, name, data), Path(name).suffix)


@pytest.mark.parametrize(
    ("extension", "entries"),
    [
        (".docx", {"[Content_Types].xml": b"", "word/document.xml": b""}),
        (".xlsx", {"[Content_Types].xml": b"", "xl/workbook.xml": b""}),
        (".pptx", {"[Content_Types].xml": b"", "ppt/presentation.xml": b""}),
        (".epub", {"mimetype": b"application/epub+zip", "META-INF/container.xml": b""}),
        (".zip", {"file.txt": b"ok"}),
    ],
)
def test_zip_container_types_are_accepted(tmp_path, extension, entries):
    path = _write(tmp_path, f"sample{extension}", _zip_bytes(entries))
    validate_upload_content(path, extension)


def test_office_container_must_match_extension(tmp_path):
    path = _write(tmp_path, "sample.docx", _zip_bytes({"word/document.xml": b""}))
    with pytest.raises(UploadValidationError):
        validate_upload_content(path, ".docx")


def test_epub_mimetype_is_validated(tmp_path):
    path = _write(tmp_path, "sample.epub", _zip_bytes({"mimetype": b"text/plain"}))
    with pytest.raises(UploadValidationError):
        validate_upload_content(path, ".epub")
