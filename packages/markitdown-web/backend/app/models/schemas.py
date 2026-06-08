"""
Pydantic request/response schemas
"""

from pydantic import BaseModel, HttpUrl
from typing import Optional


class ConvertUrlRequest(BaseModel):
    url: str
    output_type: str = "raw"
    llm_enabled: bool = False


class TaskResponse(BaseModel):
    task_id: str
    status: str
    filename: Optional[str] = None
    source_url: Optional[str] = None
    file_size: Optional[int] = None
    detected_format: Optional[str] = None
    markdown_preview: Optional[str] = None
    markdown_full: Optional[str] = None
    markdown_length: Optional[int] = None
    created_at: Optional[str] = None
    completed_at: Optional[str] = None
    error_message: Optional[str] = None


class HistoryItem(BaseModel):
    task_id: str
    filename: str
    file_size: int
    detected_format: str
    markdown_length: int
    status: str
    created_at: str
    completed_at: Optional[str] = None


class HistoryResponse(BaseModel):
    items: list[HistoryItem]
    total: int
    page: int
    limit: int


class FormatCategory(BaseModel):
    category: str
    extensions: list[str] = []
    urls: list[str] = []
    description: str = ""
    icon: str = "file"


class FormatsResponse(BaseModel):
    formats: list[FormatCategory]
    total_count: int
    max_file_size_mb: int
