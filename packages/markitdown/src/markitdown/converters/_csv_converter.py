import csv
import io
from typing import BinaryIO, Any
from charset_normalizer import from_bytes
from .._base_converter import DocumentConverter, DocumentConverterResult
from .._stream_info import StreamInfo
from .._exceptions import ResourceLimitExceeded
from .._parser_limits import ParserLimits, read_stream_limited

ACCEPTED_MIME_TYPE_PREFIXES = [
    "text/csv",
    "application/csv",
]
ACCEPTED_FILE_EXTENSIONS = [".csv"]


class CsvConverter(DocumentConverter):
    """
    Converts CSV files to Markdown tables.
    """

    def __init__(self):
        super().__init__()

    def accepts(
        self,
        file_stream: BinaryIO,
        stream_info: StreamInfo,
        **kwargs: Any,  # Options to pass to the converter
    ) -> bool:
        mimetype = (stream_info.mimetype or "").lower()
        extension = (stream_info.extension or "").lower()
        if extension in ACCEPTED_FILE_EXTENSIONS:
            return True
        for prefix in ACCEPTED_MIME_TYPE_PREFIXES:
            if mimetype.startswith(prefix):
                return True
        return False

    def convert(
        self,
        file_stream: BinaryIO,
        stream_info: StreamInfo,
        **kwargs: Any,  # Options to pass to the converter
    ) -> DocumentConverterResult:
        limits = kwargs.get("_parser_limits") or ParserLimits.from_env()
        raw = read_stream_limited(file_stream, limits.max_csv_bytes)
        content = (
            raw.decode(stream_info.charset)
            if stream_info.charset
            else str(from_bytes(raw).best())
        )

        # Parse CSV content with explicit row and column bounds.
        reader = csv.reader(io.StringIO(content))
        try:
            header = next(reader)
        except StopIteration:
            return DocumentConverterResult(markdown="")
        if len(header) > limits.max_csv_columns:
            raise ResourceLimitExceeded("CSV 列数超过限制")

        markdown_table = ["| " + " | ".join(header) + " |"]
        markdown_table.append("| " + " | ".join(["---"] * len(header)) + " |")
        row_count = 1
        for row in reader:
            row_count += 1
            if row_count > limits.max_csv_rows:
                raise ResourceLimitExceeded("CSV 行数超过限制")
            if len(row) > limits.max_csv_columns:
                raise ResourceLimitExceeded("CSV 列数超过限制")
            row = row[: len(header)] + [""] * max(0, len(header) - len(row))
            markdown_table.append("| " + " | ".join(row) + " |")

        result = "\n".join(markdown_table)

        return DocumentConverterResult(markdown=result)
