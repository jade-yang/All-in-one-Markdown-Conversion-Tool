import asyncio
import logging
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.db import database as db
from app.errors import ConversionError, EmptyContentError, describe_error
from app.services import conversion_worker_server as worker
from app.services import convert_service as service_module


def _worker_client(tmp_path, monkeypatch):
    uploads = tmp_path / "uploads"
    results = tmp_path / "results"
    uploads.mkdir()
    results.mkdir()
    monkeypatch.setattr(worker, "UPLOAD_DIR", uploads)
    monkeypatch.setattr(worker, "RESULTS_DIR", results)
    monkeypatch.setattr(worker, "CONVERSION_WORKER_SECRET", "s" * 32)
    client = TestClient(worker.app)
    headers = {"Authorization": "Bearer " + "s" * 32}
    return uploads, results, client, headers


def test_worker_html_conversion_uses_stream_info_and_returns_title(
    tmp_path, monkeypatch
):
    uploads, results, client, headers = _worker_client(tmp_path, monkeypatch)
    html = (
        "<html><head><title>示例页面 - Site</title></head><body>"
        "<nav>导航栏噪声</nav>"
        "<main><article><h1>示例页面</h1>"
        '<p>这是正文内容，包含<a href="guide.html">相对链接</a>。</p>'
        "<ul><li>条目一</li></ul><table><tr><th>列</th></tr><tr><td>值</td></tr></table>"
        "</article></main><footer>页脚噪声</footer></body></html>"
    )
    source = uploads / "task-html.url.html"
    source.write_bytes(html.encode("gbk"))
    output = results / "task-html.md"

    response = client.post(
        "/internal/convert",
        headers=headers,
        json={
            "task_id": "task-html",
            "input_path": str(source),
            "output_path": str(output),
            "source_url": "https://example.com/docs/page.html",
            "mimetype": "text/html",
            "charset": "gbk",
        },
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["title"] == "示例页面 - Site"
    markdown = output.read_text(encoding="utf-8")
    assert markdown.startswith("# 示例页面\n")
    assert markdown.count("# 示例页面") == 1
    assert "这是正文内容" in markdown
    assert "(https://example.com/docs/guide.html)" in markdown
    assert "条目一" in markdown and "| 列" in markdown
    assert "导航栏噪声" not in markdown
    assert "页脚噪声" not in markdown
    assert payload["length"] == len(markdown)
    leftovers = [p for p in results.iterdir() if p.name != "task-html.md"]
    assert leftovers == []


def test_worker_empty_content_returns_structured_error(tmp_path, monkeypatch):
    uploads, results, client, headers = _worker_client(tmp_path, monkeypatch)
    source = uploads / "task-empty.txt"
    source.write_text("   \n\t\n", encoding="utf-8")
    output = results / "task-empty.md"

    response = client.post(
        "/internal/convert",
        headers=headers,
        json={
            "task_id": "task-empty",
            "input_path": str(source),
            "output_path": str(output),
        },
    )

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["error_code"] == "EMPTY_CONTENT"
    assert detail["error_stage"] == "parse"
    assert detail["retryable"] is False
    assert detail["error"] and "Traceback" not in detail["error"]
    assert not list(results.glob("*empty*"))


class _FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


class _FakeAsyncClient:
    instances = []
    response = _FakeResponse(200, {"length": 1})

    def __init__(self, *args, **kwargs):
        self.posts = []
        _FakeAsyncClient.instances.append(self)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def post(self, url, headers=None, json=None):
        self.posts.append({"url": url, "headers": headers, "json": json})
        return _FakeAsyncClient.response


def test_worker_client_parses_structured_422_errors(tmp_path):
    _FakeAsyncClient.instances = []
    _FakeAsyncClient.response = _FakeResponse(
        422,
        {
            "detail": {
                "error": "目标网站拒绝访问（HTTP 403）",
                "error_code": "HTTP_403",
                "error_stage": "fetch",
                "http_status": 403,
                "retryable": False,
            }
        },
    )
    input_path = tmp_path / "task-1.url.html"
    input_path.write_text("<html></html>", encoding="utf-8")
    with (
        patch.object(service_module, "CONVERSION_WORKER_SECRET", "s" * 32),
        patch.object(service_module, "RESULTS_DIR", tmp_path),
        patch.object(service_module.httpx, "AsyncClient", _FakeAsyncClient),
    ):
        with pytest.raises(ConversionError) as exc_info:
            asyncio.run(
                service_module.conversion_worker_client.convert(
                    "task-1",
                    input_path,
                    source_url="https://example.com/page",
                    mimetype="text/html",
                    charset="utf-8",
                )
            )
    err = exc_info.value
    assert err.code == "HTTP_403"
    assert err.stage == "fetch"
    assert err.http_status == 403
    assert err.retryable is False
    posted = _FakeAsyncClient.instances[0].posts[0]
    assert posted["json"]["source_url"] == "https://example.com/page"
    assert posted["json"]["mimetype"] == "text/html"
    assert posted["json"]["charset"] == "utf-8"


def test_worker_client_maps_429_to_retryable_worker_busy(tmp_path):
    _FakeAsyncClient.instances = []
    _FakeAsyncClient.response = _FakeResponse(429, {"detail": "busy"})
    input_path = tmp_path / "task-2.txt"
    input_path.write_text("hello", encoding="utf-8")
    with (
        patch.object(service_module, "CONVERSION_WORKER_SECRET", "s" * 32),
        patch.object(service_module, "RESULTS_DIR", tmp_path),
        patch.object(service_module.httpx, "AsyncClient", _FakeAsyncClient),
    ):
        with pytest.raises(service_module.WorkerBusyError) as exc_info:
            asyncio.run(
                service_module.conversion_worker_client.convert("task-2", input_path)
            )
    assert exc_info.value.code == "WORKER_BUSY"
    assert exc_info.value.retryable is True


def test_url_conversion_passes_stream_info_and_persists_metadata(tmp_path):
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    resource = SimpleNamespace(
        content=b"<html><body><h1>x</h1></body></html>",
        final_url="https://example.com/final/page.html",
        headers={"content-type": "text/html; charset=gbk"},
    )
    with (
        patch.object(service_module, "UPLOAD_DIR", uploads),
        patch.object(service_module, "download_url", return_value=resource) as download,
        patch.object(service_module, "save_task") as save,
        patch.object(service_module, "update_task_result") as update,
        patch.object(service_module.ws_manager, "send", new_callable=AsyncMock),
        patch.object(
            service_module.convert_service,
            "_run_worker",
            new_callable=AsyncMock,
            return_value=("# 页面标题\n\n正文内容", 12),
        ) as run,
    ):
        asyncio.run(
            service_module.convert_service.convert_url(
                "https://example.com/page.html",
                "task-url",
                "tenant-1",
                "user-1",
            )
        )

    download.assert_called_once_with("https://example.com/page.html")
    save.assert_called_once()
    assert save.call_args.kwargs["source_url"] == "https://example.com/page.html"
    stream_info = run.await_args.kwargs["stream_info"]
    assert stream_info == {
        "source_url": "https://example.com/final/page.html",
        "mimetype": "text/html",
        "charset": "gbk",
    }
    assert not (uploads / "task-url.url.html").exists()
    assert update.call_args.args[0] == "task-url"
    assert update.call_args.args[1] == "completed"
    assert update.call_args.kwargs["page_title"] == "页面标题"
    assert isinstance(update.call_args.kwargs["duration_ms"], int)
    assert update.call_args.kwargs["duration_ms"] >= 0


def test_url_failure_is_persisted_with_structured_fields_and_logged(tmp_path, caplog):
    class FetchError(Exception):
        code = "HTTP_403"
        stage = "fetch"
        http_status = 403
        retryable = False
        message = "目标网站拒绝访问（HTTP 403），请稍后重试或更换链接"

    uploads = tmp_path / "uploads"
    uploads.mkdir()
    send_mock = AsyncMock()
    with (
        patch.object(service_module, "UPLOAD_DIR", uploads),
        patch.object(service_module, "download_url", side_effect=FetchError()),
        patch.object(service_module, "save_task"),
        patch.object(service_module, "update_task_result") as update,
        patch.object(service_module.ws_manager, "send", send_mock),
        caplog.at_level(logging.ERROR, logger=service_module.logger.name),
    ):
        asyncio.run(
            service_module.convert_service.convert_url(
                "https://blocked.example/private",
                "task-fail",
                "tenant-1",
                "user-1",
            )
        )

    assert update.call_args.args[1] == "failed"
    assert update.call_args.args[4] == FetchError.message
    assert update.call_args.kwargs["error_code"] == "HTTP_403"
    assert update.call_args.kwargs["error_code"] == "HTTP_403"
    assert update.call_args.kwargs["error_stage"] == "fetch"
    assert update.call_args.kwargs["http_status"] == 403
    assert isinstance(update.call_args.kwargs["duration_ms"], int)
    log_text = caplog.text
    assert "https://blocked.example/private" in log_text
    assert "error_code=HTTP_403" in log_text
    assert "error_stage=fetch" in log_text
    assert "http_status=403" in log_text
    assert "duration_ms=" in log_text
    assert "FetchError" in log_text
    failed_events = [c for c in send_mock.await_args_list if c.args[1] == "failed"]
    assert failed_events
    event = failed_events[-1].args[2]
    assert event["error_code"] == "HTTP_403"
    assert event["error_stage"] == "fetch"
    assert "Traceback" not in event["error"]


def test_save_task_failure_marks_task_failed_and_does_not_escape(tmp_path):
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    with (
        patch.object(service_module, "UPLOAD_DIR", uploads),
        patch.object(
            service_module, "save_task", side_effect=RuntimeError("db write failed")
        ),
        patch.object(service_module, "update_task_result") as update,
        patch.object(service_module.ws_manager, "send", new_callable=AsyncMock),
        patch.object(
            service_module.convert_service,
            "_run_worker",
            new_callable=AsyncMock,
            return_value=("# ok", 4),
        ),
    ):
        asyncio.run(
            service_module.convert_service.convert_url(
                "https://example.com/page.html",
                "task-save-fail",
                "tenant-1",
                "user-1",
            )
        )
    assert update.call_args.args[0] == "task-save-fail"
    assert update.call_args.args[1] == "failed"
    assert update.call_args.args[4]  # client-safe failure message persisted
    assert "db write failed" not in update.call_args.args[4]


def test_initial_ws_send_failure_still_persists_failed_status(tmp_path):
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    send_mock = AsyncMock(side_effect=RuntimeError("ws down"))
    with (
        patch.object(service_module, "UPLOAD_DIR", uploads),
        patch.object(service_module, "save_task"),
        patch.object(service_module, "update_task_result") as update,
        patch.object(service_module.ws_manager, "send", send_mock),
        patch.object(
            service_module.convert_service,
            "_run_worker",
            new_callable=AsyncMock,
            return_value=("# ok", 4),
        ),
    ):
        asyncio.run(
            service_module.convert_service.convert_url(
                "https://example.com/page.html",
                "task-ws-fail",
                "tenant-1",
                "user-1",
            )
        )
    assert update.call_args.args[0] == "task-ws-fail"
    assert update.call_args.args[1] == "failed"
    assert update.call_args.args[4]  # error message persisted
    assert send_mock.await_count >= 2  # initial failed send + best-effort failed event


def test_describe_error_maps_codes_and_hides_internal_messages():
    empty = describe_error(EmptyContentError())
    assert (empty.code, empty.stage, empty.retryable) == (
        "EMPTY_CONTENT",
        "parse",
        False,
    )
    timeout = describe_error(TimeoutError("internal timeout details"))
    assert timeout.code == "CONVERSION_TIMEOUT"
    assert timeout.stage == "worker" and timeout.retryable is True
    assert "internal" not in timeout.message

    class SafeUrlError(Exception):
        code = "HTTP_429"
        stage = "fetch"
        http_status = 429
        retryable = True
        message = "目标网站请求过于频繁，请稍后重试"

    info = describe_error(SafeUrlError())
    assert info.code == "HTTP_429"
    assert info.stage == "fetch"
    assert info.http_status == 429
    assert info.retryable is True
    assert info.to_dict()["error"] == SafeUrlError.message

    generic = describe_error(ValueError("secret /srv/internal/path token=abc"))
    assert generic.code == "CONVERT_FAILED"
    assert "secret" not in generic.message
    assert "/srv/internal" not in generic.message


def _fresh_db(tmp_path):
    db_path = tmp_path / "db" / "test.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return db_path


def test_database_persists_reliability_fields_and_rolling_hourly_stats(tmp_path):
    db_path = _fresh_db(tmp_path)
    with patch.object(db, "DATABASE_PATH", db_path):
        db.init_db()
        db.save_task(
            "t-ok",
            "tenant-1",
            "user-1",
            "127.0.0.1",
            "processing",
            filename="page.html",
            detected_format=".html",
        )
        db.update_task_result(
            "t-ok",
            "completed",
            "# 页面标题\n\n正文",
            10,
            None,
            duration_ms=4321,
            page_title="页面标题",
        )
        db.save_task(
            "t-url",
            "tenant-1",
            "user-1",
            "127.0.0.1",
            "processing",
            source_url="https://example.com/x",
        )
        db.update_task_result(
            "t-url",
            "failed",
            "",
            0,
            "目标网站拒绝访问（HTTP 403）",
            error_code="HTTP_403",
            error_stage="fetch",
            http_status=403,
            duration_ms=250,
        )
        db.save_task(
            "t-other",
            "tenant-2",
            "user-2",
            "127.0.0.1",
            "processing",
            source_url="https://example.org/y",
        )
        db.update_task_result("t-other", "completed", "# Other", 7)

        ok_status = db.get_task_status("t-ok", "tenant-1")
        assert ok_status["page_title"] == "页面标题"
        assert ok_status["duration_ms"] == 4321
        assert ok_status["error_code"] is None

        failed_status = db.get_task_status("t-url", "tenant-1")
        assert failed_status["error_code"] == "HTTP_403"
        assert failed_status["error_stage"] == "fetch"
        assert failed_status["http_status"] == 403
        assert failed_status["duration_ms"] == 250
        assert failed_status["error_message"].startswith("目标网站拒绝访问")
        assert failed_status["source_url"] == "https://example.com/x"

        rows, total = db.get_history("tenant-1")
        assert total == 2
        row_by_id = {row["task_id"]: row for row in rows}
        assert row_by_id["t-ok"]["page_title"] == "页面标题"
        assert row_by_id["t-ok"]["duration_ms"] == 4321
        assert row_by_id["t-url"]["error_code"] == "HTTP_403"
        assert row_by_id["t-url"]["http_status"] == 403

        stats = db.get_dashboard_stats("tenant-1")
        assert stats["total_conversions"] == 2
        assert len(stats["hourly"]) == 24
        assert sum(point["cnt"] for point in stats["hourly"]) == 2
        assert all(point["start"] and point["label"] for point in stats["hourly"])
        assert stats["hourly"][-1]["cnt"] == 2
        assert len(stats["recent"]) == 2
        assert any(item["duration_ms"] == 4321 for item in stats["recent"])


def test_database_migrates_legacy_table_without_reliability_columns(tmp_path):
    import sqlite3

    db_path = _fresh_db(tmp_path)
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE conversions (
            task_id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL DEFAULT '',
            tenant_id TEXT NOT NULL DEFAULT '',
            created_by TEXT,
            client_ip TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'processing',
            filename TEXT,
            source_url TEXT,
            file_size INTEGER,
            detected_format TEXT,
            markdown_preview TEXT,
            markdown_full TEXT,
            markdown_length INTEGER,
            error_message TEXT,
            created_at TEXT NOT NULL,
            completed_at TEXT
        )
        """
    )
    conn.commit()
    conn.close()

    with patch.object(db, "DATABASE_PATH", db_path):
        db.init_db()
        conn = sqlite3.connect(db_path)
        columns = {row[1] for row in conn.execute("PRAGMA table_info(conversions)")}
        conn.close()
    for column in (
        "error_code",
        "error_stage",
        "http_status",
        "duration_ms",
        "page_title",
    ):
        assert column in columns
