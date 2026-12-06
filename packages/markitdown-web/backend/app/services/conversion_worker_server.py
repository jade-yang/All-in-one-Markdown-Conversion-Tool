"""Network-isolated document parsing service."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import uuid
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from ..config import (
    CONVERSION_TIMEOUT_SECONDS,
    CONVERSION_WORKER_SECRET,
    RESULTS_DIR,
    UPLOAD_DIR,
    WORKER_MAX_CONCURRENCY,
)
from ..errors import install_error_handlers

logger = logging.getLogger(__name__)
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
install_error_handlers(app)
_semaphore = asyncio.Semaphore(WORKER_MAX_CONCURRENCY)
_TASK_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class ConvertRequest(BaseModel):
    task_id: str = Field(..., min_length=1, max_length=64)
    input_path: str = Field(..., max_length=4096)
    output_path: str = Field(..., max_length=4096)


class WorkerConversionError(RuntimeError):
    pass


def _kill_process_tree(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    if os.name != "nt":
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=2)
            return
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            return
    taskkill = shutil.which("taskkill")
    if taskkill:
        subprocess.run(
            [taskkill, "/PID", str(process.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        process.kill()
    process.wait()


def _read_error(path: Path, returncode: int) -> str:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return str(payload.get("error") or "转换失败")
    except Exception:
        return f"转换进程异常退出（{returncode}）"


def _run_conversion(task_id: str, input_path: Path, output_path: Path) -> dict:
    token = uuid.uuid4().hex
    temporary_output = output_path.with_name(f".{task_id}.{token}.tmp")
    metadata_path = output_path.with_name(f".{task_id}.{token}.json")
    error_path = output_path.with_name(f".{task_id}.{token}.error")
    command = [
        sys.executable,
        "-m",
        "app.services.conversion_worker",
        "--file",
        str(input_path),
        "--output",
        str(temporary_output),
        "--metadata",
        str(metadata_path),
        "--error",
        str(error_path),
    ]
    env = os.environ.copy()
    backend_dir = str(Path(__file__).resolve().parents[2])
    env["PYTHONPATH"] = backend_dir + os.pathsep + env.get("PYTHONPATH", "")
    env.pop("CONVERSION_WORKER_SECRET", None)
    process = subprocess.Popen(
        command,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=env,
        start_new_session=os.name != "nt",
    )
    try:
        try:
            returncode = process.wait(timeout=CONVERSION_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired as exc:
            _kill_process_tree(process)
            raise WorkerConversionError(
                f"转换超时（{CONVERSION_TIMEOUT_SECONDS:g} 秒）"
            ) from exc
        if returncode != 0:
            raise WorkerConversionError(_read_error(error_path, returncode))
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        os.replace(temporary_output, output_path)
        return {"length": int(metadata["length"]), "bytes": int(metadata["bytes"])}
    finally:
        for path in (temporary_output, metadata_path, error_path):
            path.unlink(missing_ok=True)


def _authorized(authorization: str | None) -> bool:
    if not authorization or len(CONVERSION_WORKER_SECRET) < 32:
        return False
    scheme, _, token = authorization.partition(" ")
    return scheme.lower() == "bearer" and secrets.compare_digest(
        token.strip(), CONVERSION_WORKER_SECRET
    )


def _validated_paths(payload: ConvertRequest) -> tuple[Path, Path]:
    if not _TASK_ID_RE.fullmatch(payload.task_id):
        raise HTTPException(status_code=400, detail="Invalid task id")
    upload_root = UPLOAD_DIR.resolve()
    result_root = RESULTS_DIR.resolve()
    input_path = Path(payload.input_path).resolve()
    output_path = Path(payload.output_path).resolve()
    if (
        input_path.parent != upload_root
        or not input_path.name.startswith(f"{payload.task_id}.")
        or not input_path.is_file()
        or input_path.is_symlink()
    ):
        raise HTTPException(status_code=400, detail="Invalid input path")
    if output_path != result_root / f"{payload.task_id}.md":
        raise HTTPException(status_code=400, detail="Invalid output path")
    return input_path, output_path


@app.get("/internal/health")
async def health():
    return {"status": "ok", "service": "markitdown-conversion-worker"}


@app.post("/internal/convert")
async def convert(
    payload: ConvertRequest,
    authorization: str | None = Header(default=None),
):
    if not _authorized(authorization):
        raise HTTPException(status_code=401, detail="Invalid worker credentials")
    input_path, output_path = _validated_paths(payload)
    async with _semaphore:
        try:
            result = await asyncio.to_thread(
                _run_conversion, payload.task_id, input_path, output_path
            )
        except WorkerConversionError as exc:
            logger.warning(
                "Worker conversion failed task_id=%s error_type=%s",
                payload.task_id,
                type(exc).__name__,
            )
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    logger.info("Worker conversion completed task_id=%s", payload.task_id)
    return {"status": "completed", **result}
