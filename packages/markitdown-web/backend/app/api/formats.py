"""
Formats API — supported file type listing
"""

from fastapi import APIRouter

from ..config import MAX_FILE_SIZE_MB
from ..models.schemas import FormatsResponse, FormatCategory

router = APIRouter()

FORMATS_DATA = [
    FormatCategory(
        category="文档",
        extensions=[".pdf", ".docx", ".xlsx", ".xls", ".pptx"],
        description="Office 文档 & PDF",
        icon="file-text",
    ),
    FormatCategory(
        category="图片",
        extensions=[".jpg", ".jpeg", ".png"],
        description="图片 (含 EXIF + LLM 描述)",
        icon="image",
    ),
    FormatCategory(
        category="网页",
        extensions=[".html", ".htm"],
        urls=["YouTube", "Wikipedia", "Bing"],
        description="HTML / YouTube 字幕 / 维基百科",
        icon="globe",
    ),
    FormatCategory(
        category="音频",
        extensions=[".wav", ".mp3", ".m4a", ".mp4"],
        description="音频转录文本",
        icon="music",
    ),
    FormatCategory(
        category="数据",
        extensions=[".csv", ".json", ".jsonl", ".txt", ".md"],
        description="CSV 表格 / JSON / 纯文本",
        icon="table",
    ),
    FormatCategory(
        category="其他",
        extensions=[".epub", ".ipynb", ".zip", ".msg", ".rss"],
        description="电子书 / Notebook / 邮件 / 归档",
        icon="archive",
    ),
]


@router.get("")
async def list_formats():
    return FormatsResponse(
        formats=FORMATS_DATA,
        total_count=len(FORMATS_DATA),
        max_file_size_mb=MAX_FILE_SIZE_MB,
    )
