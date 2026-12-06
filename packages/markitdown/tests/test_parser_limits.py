import io
import json

import pytest

from markitdown import MarkItDown, ResourceLimitExceeded, StreamInfo
from markitdown._parser_limits import ParserLimits, read_stream_limited
from markitdown.converters import CsvConverter, HtmlConverter, IpynbConverter


class NonSeekableStream:
    def __init__(self, data: bytes):
        self._stream = io.BytesIO(data)

    def read(self, size=-1):
        return self._stream.read(size)

    def seekable(self):
        return False


def test_limited_reader_rejects_streams_that_lie_about_size():
    with pytest.raises(ResourceLimitExceeded):
        read_stream_limited(NonSeekableStream(b"123456"), 5)


def test_non_seekable_conversion_input_is_bounded():
    converter = MarkItDown(parser_limits=ParserLimits(max_input_bytes=5))
    with pytest.raises(ResourceLimitExceeded):
        converter.convert_stream(
            NonSeekableStream(b"123456"),
            stream_info=StreamInfo(extension=".txt", mimetype="text/plain"),
        )


def test_conversion_output_is_bounded():
    converter = MarkItDown(parser_limits=ParserLimits(max_output_bytes=4))
    with pytest.raises(ResourceLimitExceeded):
        converter.convert_stream(
            io.BytesIO(b"hello"),
            stream_info=StreamInfo(extension=".txt", mimetype="text/plain"),
        )


def test_html_parser_input_is_bounded():
    converter = HtmlConverter()
    with pytest.raises(ResourceLimitExceeded):
        converter.convert(
            io.BytesIO(b"<p>hello</p>"),
            StreamInfo(extension=".html", mimetype="text/html"),
            _parser_limits=ParserLimits(max_html_bytes=4),
        )


def test_csv_rows_and_columns_are_bounded():
    converter = CsvConverter()
    with pytest.raises(ResourceLimitExceeded, match="行数"):
        converter.convert(
            io.BytesIO(b"a,b\n1,2\n3,4\n"),
            StreamInfo(extension=".csv", mimetype="text/csv"),
            _parser_limits=ParserLimits(max_csv_rows=2),
        )
    with pytest.raises(ResourceLimitExceeded, match="列数"):
        converter.convert(
            io.BytesIO(b"a,b,c\n"),
            StreamInfo(extension=".csv", mimetype="text/csv"),
            _parser_limits=ParserLimits(max_csv_columns=2),
        )


def test_notebook_cell_count_is_bounded():
    notebook = {"cells": [{"cell_type": "markdown", "source": ["x"]}] * 3}
    converter = IpynbConverter()
    with pytest.raises(ResourceLimitExceeded, match="单元格"):
        converter.convert(
            io.BytesIO(json.dumps(notebook).encode("utf-8")),
            StreamInfo(extension=".ipynb", mimetype="application/json"),
            _parser_limits=ParserLimits(max_notebook_cells=2),
        )
