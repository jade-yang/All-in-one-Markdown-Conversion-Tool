import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.services import conversion_worker_server as worker
from app.services import convert_service as service_module


def test_worker_requires_shared_secret(tmp_path, monkeypatch):
    uploads = tmp_path / "uploads"
    results = tmp_path / "results"
    uploads.mkdir()
    results.mkdir()
    monkeypatch.setattr(worker, "UPLOAD_DIR", uploads)
    monkeypatch.setattr(worker, "RESULTS_DIR", results)
    monkeypatch.setattr(worker, "CONVERSION_WORKER_SECRET", "s" * 32)
    source = uploads / "task-1.txt"
    source.write_text("hello", encoding="utf-8")
    client = TestClient(worker.app)
    response = client.post(
        "/internal/convert",
        json={
            "task_id": "task-1",
            "input_path": str(source),
            "output_path": str(results / "task-1.md"),
        },
    )
    assert response.status_code == 401


def test_worker_converts_only_task_scoped_paths(tmp_path, monkeypatch):
    uploads = tmp_path / "uploads"
    results = tmp_path / "results"
    uploads.mkdir()
    results.mkdir()
    monkeypatch.setattr(worker, "UPLOAD_DIR", uploads)
    monkeypatch.setattr(worker, "RESULTS_DIR", results)
    monkeypatch.setattr(worker, "CONVERSION_WORKER_SECRET", "s" * 32)
    source = uploads / "task-1.txt"
    source.write_text("hello from sandbox", encoding="utf-8")
    output = results / "task-1.md"
    client = TestClient(worker.app)
    headers = {"Authorization": "Bearer " + "s" * 32}

    traversed = client.post(
        "/internal/convert",
        headers=headers,
        json={
            "task_id": "task-1",
            "input_path": str(tmp_path / "outside.txt"),
            "output_path": str(output),
        },
    )
    assert traversed.status_code == 400

    converted = client.post(
        "/internal/convert",
        headers=headers,
        json={
            "task_id": "task-1",
            "input_path": str(source),
            "output_path": str(output),
        },
    )
    assert converted.status_code == 200
    assert converted.json()["length"] == len("hello from sandbox")
    assert output.read_text(encoding="utf-8") == "hello from sandbox"


def test_url_conversion_downloads_in_backend_and_cleans_up(tmp_path, monkeypatch):
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    monkeypatch.setattr(service_module, "UPLOAD_DIR", uploads)
    resource = SimpleNamespace(
        content=b"downloaded text",
        final_url="https://example.com/file.txt",
        headers={"content-type": "text/plain"},
    )
    service = service_module.convert_service
    with (
        patch.object(service_module, "download_url", return_value=resource) as download,
        patch.object(service_module, "save_task"),
        patch.object(service_module, "update_task_result") as update,
        patch.object(service_module.ws_manager, "send", new_callable=AsyncMock),
        patch.object(
            service, "_run_worker", new_callable=AsyncMock, return_value=("preview", 15)
        ) as run,
    ):
        asyncio.run(
            service.convert_url(
                "https://example.com/file.txt",
                "task-1",
                "tenant-1",
                "user-1",
            )
        )

    download.assert_called_once_with("https://example.com/file.txt")
    run.assert_awaited_once()
    worker_input = run.await_args.kwargs["file_path"]
    assert worker_input.name == "task-1.url.txt"
    assert not worker_input.exists()
    assert update.call_args.args[1] == "completed"
