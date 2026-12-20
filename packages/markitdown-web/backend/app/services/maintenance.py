"""Retention cleanup for task metadata, uploads, results, and rate logs."""

from __future__ import annotations

import datetime as _dt
import logging
from pathlib import Path

from ..config import (
    CLEANUP_INTERVAL_SECONDS,
    RESULT_TTL_HOURS,
    RESULTS_DIR,
    STALE_TASK_HOURS,
    UPLOAD_DIR,
    UPLOAD_TTL_HOURS,
)
from ..db.auth import delete_expired_sessions
from ..db.database import (
    delete_expired_tasks,
    expire_stale_tasks,
    list_all_task_ids,
    list_terminal_tasks_completed_before,
)
from .rate_limiter import cleanup_rate_logs

logger = logging.getLogger(__name__)


def _now() -> _dt.datetime:
    return _dt.datetime.now(_dt.UTC)


def _cutoff_iso(hours: float, now: _dt.datetime) -> str:
    return (now - _dt.timedelta(hours=hours)).isoformat()


def _remove_matching(directory: Path, task_id: str) -> None:
    if not directory.exists():
        return
    for path in directory.iterdir():
        if path.is_file() and path.name.startswith(f"{task_id}."):
            path.unlink(missing_ok=True)


def _remove_result_files(task_id: str) -> None:
    RESULTS_DIR.joinpath(f"{task_id}.md").unlink(missing_ok=True)
    _remove_matching(RESULTS_DIR, task_id)


def _remove_upload_files(task_id: str) -> None:
    _remove_matching(UPLOAD_DIR, task_id)


def _remove_task_files(task_id: str) -> None:
    _remove_result_files(task_id)
    _remove_upload_files(task_id)


def _sweep_orphan_files(valid_task_ids: set[str], now: _dt.datetime) -> int:
    """Delete files that have no database row once they outlive their TTL by mtime.

    Rows are deleted before files in some historical paths, which used to
    orphan files permanently because cleanup only acted on rows it deleted
    itself. This sweep is the safety net: a file whose task id is not in
    the database and whose mtime is older than its directory TTL (upload
    TTL for uploads, result TTL for results) is removed. The age grace
    protects in-flight writes (file created moments before its row).
    """
    removed = 0
    for directory, ttl_hours in (
        (UPLOAD_DIR, UPLOAD_TTL_HOURS),
        (RESULTS_DIR, RESULT_TTL_HOURS),
    ):
        if not directory.exists():
            continue
        cutoff_ts = (now - _dt.timedelta(hours=ttl_hours)).timestamp()
        for path in directory.iterdir():
            try:
                if not path.is_file():
                    continue
                if path.name.split(".", 1)[0] in valid_task_ids:
                    continue
                if path.stat().st_mtime >= cutoff_ts:
                    continue
                path.unlink()
                removed += 1
            except OSError:
                logger.warning("Failed to sweep orphan file %s", path, exc_info=True)
    return removed


def cleanup_expired_data() -> int:
    """Purge expired tasks/files and return the number of DB rows removed."""
    now = _now()

    # 1. Non-terminal tasks stuck far beyond any plausible conversion time:
    #    mark them failed and remove their files immediately.
    stale_ids = expire_stale_tasks(_cutoff_iso(STALE_TASK_HOURS, now), now.isoformat())
    for task_id in stale_ids:
        _remove_task_files(task_id)
    if stale_ids:
        logger.info("Expired %d stale non-terminal tasks", len(stale_ids))

    # 2. Upload files are only needed while converting; drop them once the
    #    (already terminal) task is older than the upload TTL.
    for task_id in list_terminal_tasks_completed_before(
        _cutoff_iso(UPLOAD_TTL_HOURS, now)
    ):
        _remove_upload_files(task_id)

    # 3. Result TTL: delete the row and the result file. The upload file is
    #    intentionally not tied to this step so UPLOAD_TTL_HOURS can be
    #    longer than RESULT_TTL_HOURS; step 4 reaps it by mtime later.
    task_ids = delete_expired_tasks(_cutoff_iso(RESULT_TTL_HOURS, now))
    for task_id in task_ids:
        _remove_result_files(task_id)

    # 4. Safety net for files whose rows are already gone (orphans).
    swept = _sweep_orphan_files(list_all_task_ids(), now)
    if swept:
        logger.info("Swept %d orphan files", swept)

    cleanup_rate_logs()
    delete_expired_sessions()
    return len(task_ids)


def delete_task_artifacts(task_id: str) -> None:
    _remove_task_files(task_id)


__all__ = [
    "CLEANUP_INTERVAL_SECONDS",
    "RESULT_TTL_HOURS",
    "STALE_TASK_HOURS",
    "UPLOAD_TTL_HOURS",
    "cleanup_expired_data",
    "delete_task_artifacts",
]
