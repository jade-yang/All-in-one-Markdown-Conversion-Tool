"""
MarkItDown Web Backend — Configuration
"""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

STORAGE_DIR = Path(os.getenv("STORAGE_DIR", BASE_DIR / "storage"))
UPLOAD_DIR = STORAGE_DIR / "uploads"
RESULTS_DIR = STORAGE_DIR / "results"

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

MAX_FILE_SIZE_MB = int(os.getenv("MAX_FILE_SIZE_MB", "50"))
MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024

# Only this many characters of a result are persisted in the database.
# The full result lives in RESULTS_DIR/{task_id}.md and is served/streamed
# from disk, so storing megabyte-sized blobs in SQLite is never necessary.
# (A large EPUB can easily produce many MB of Markdown text.)
RESULT_PREVIEW_LIMIT = int(os.getenv("RESULT_PREVIEW_LIMIT", "100000"))

RESULT_TTL_HOURS = int(os.getenv("RESULT_TTL_HOURS", "24"))

ALLOWED_EXTENSIONS = {
    ".pdf", ".docx", ".xlsx", ".xls", ".pptx",
    ".txt", ".md", ".json", ".jsonl",
    ".html", ".htm", ".csv", ".epub", ".ipynb",
    ".zip", ".msg", ".rss",
    ".jpg", ".jpeg", ".png",
    ".wav", ".mp3", ".m4a", ".mp4",
}

DATABASE_PATH = STORAGE_DIR / "db" / "markitdown.db"
DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
