"""Retention cleanup for task metadata, uploads, results, and rate logs."""

from __future__ import annotations

import datetime as _dt
from pathlib import Path

from ..config import CLEANUP_INTERVAL_SECONDS, RESULT_TTL_HOURS, RESULTS_DIR, UPLOAD_DIR
from ..db.auth import delete_expired_sessions
from ..db.database import delete_expired_tasks
from .rate_limiter import cleanup_rate_logs


def _cutoff_iso() -> str:
    return (
        _dt.datetime.now(_dt.UTC) - _dt.timedelta(hours=RESULT_TTL_HOURS)
    ).isoformat()


def _remove_task_files(task_id: str) -> None:
    result = RESULTS_DIR / f"{task_id}.md"
    result.unlink(missing_ok=True)
    for directory in (UPLOAD_DIR, RESULTS_DIR):
        if not directory.exists():
            continue
        for path in directory.iterdir():
            if path.is_file() and path.name.startswith(f"{task_id}."):
                path.unlink(missing_ok=True)


def cleanup_expired_data() -> int:
    """Purge expired terminal tasks and return the number removed."""
    task_ids = delete_expired_tasks(_cutoff_iso())
    for task_id in task_ids:
        _remove_task_files(task_id)

    cleanup_rate_logs()
    delete_expired_sessions()
    return len(task_ids)


def delete_task_artifacts(task_id: str) -> None:
    _remove_task_files(task_id)


__all__ = ["CLEANUP_INTERVAL_SECONDS", "cleanup_expired_data", "delete_task_artifacts"]
