"""End-to-end upload conversion tests through the isolated conversion worker.

These tests exercise the real MarkItDown conversion pipeline for representative
supported upload formats, plus the structured error contract for corrupt files.
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.services import conversion_worker_server as worker

FIXTURES = (
    Path(__file__).resolve().parents[3]
    / "markitdown"
    / "tests"
    / "test_files"
)


def _client(tmp_path, monkeypatch):
    uploads = tmp_path / "uploads"
    results = tmp_path / "results"
    uploads.mkdir()
    results.mkdir()
    monkeypatch.setattr(worker, "UPLOAD_DIR", uploads)
    monkeypatch.setattr(worker, "RESULTS_DIR", results)
    monkeypatch.setattr(worker, "CONVERSION_WORKER_SECRET", "s" * 32)
    headers = {"Authorization": "Bearer " + "s" * 32}
    return uploads, results, TestClient(worker.app), headers


@pytest.mark.skipif(not FIXTURES.is_dir(), reason="markitdown fixture files unavailable")
@pytest.mark.parametrize(
    ("fixture_name", "expected_snippets"),
    [
        ("test.pdf", ["Large language models", "Introduction"]),
        ("test.docx", ["AutoGen"]),
        ("test.xlsx", ["| Alpha", "## Sheet1"]),
        ("test.xls", ["| Alpha", "## Sheet1"]),
        ("test.pptx", ["Slide number: 1", "AutoGen"]),
        ("test.epub", ["Test EPUB Document"]),
        ("test_blog.html", ["# Does Model"]),
        ("test_mskanji.csv", ["名前"]),
        ("test.json", ["key1"]),
        ("test_notebook.ipynb", ["```python"]),
        ("test_outlook_msg.msg", ["Email Message"]),
        ("test_rss.xml", ["The Official Microsoft Blog"]),
    ],
)
def test_worker_converts_supported_upload_formats(
    tmp_path, monkeypatch, fixture_name, expected_snippets
):
    uploads, results, client, headers = _client(tmp_path, monkeypatch)
    source = FIXTURES / fixture_name
    task_id = "upload-task"
    target = uploads / f"{task_id}{source.suffix}"
    target.write_bytes(source.read_bytes())
    output = results / f"{task_id}.md"

    response = client.post(
        "/internal/convert",
        headers=headers,
        json={
            "task_id": task_id,
            "input_path": str(target),
            "output_path": str(output),
        },
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    markdown = output.read_text(encoding="utf-8")
    assert payload["length"] == len(markdown)
    assert payload["length"] > 20
    for snippet in expected_snippets:
        assert snippet in markdown, f"missing {snippet!r} in {fixture_name} output"


def test_worker_preserves_chinese_markdown_structure(tmp_path, monkeypatch):
    uploads, results, client, headers = _client(tmp_path, monkeypatch)
    source = uploads / "task-zh.md"
    source.write_text(
        "# 中文标题\n\n正文包含**加粗**和[链接](https://example.com)。\n\n"
        "- 第一项\n- 第二项\n\n| 列一 | 列二 |\n| --- | --- |\n| 值 | 结果 |\n",
        encoding="utf-8",
    )
    output = results / "task-zh.md"

    response = client.post(
        "/internal/convert",
        headers=headers,
        json={
            "task_id": "task-zh",
            "input_path": str(source),
            "output_path": str(output),
        },
    )

    assert response.status_code == 200, response.text
    markdown = output.read_text(encoding="utf-8")
    assert "# 中文标题" in markdown
    assert "**加粗**" in markdown
    assert "[链接](https://example.com)" in markdown
    assert "- 第一项" in markdown
    assert "| 列一 | 列二 |" in markdown


def test_worker_corrupt_document_returns_structured_convert_error(tmp_path, monkeypatch):
    import zipfile

    uploads, results, client, headers = _client(tmp_path, monkeypatch)
    source = uploads / "task-broken.docx"
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", "<not-valid")
    output = results / "task-broken.md"

    response = client.post(
        "/internal/convert",
        headers=headers,
        json={
            "task_id": "task-broken",
            "input_path": str(source),
            "output_path": str(output),
        },
    )

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["error_code"] == "CONVERT_FAILED"
    assert detail["error_stage"] == "parse"
    assert detail["retryable"] is False
    assert "Traceback" not in detail["error"]
    assert not output.exists()
