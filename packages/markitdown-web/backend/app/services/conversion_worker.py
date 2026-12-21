"""File-only parser process used inside the network-isolated worker."""

from __future__ import annotations

import argparse
import json
import os
import traceback
from pathlib import Path

from markitdown import MarkItDown, ResourceLimitExceeded, StreamInfo

from ..errors import EmptyContentError, describe_error


def _convert(
    file_path: str, stream_info: StreamInfo | None = None
) -> tuple[str, str | None]:
    result = MarkItDown().convert_local(file_path, stream_info=stream_info)
    return result.text_content, result.title


def _stream_info_from_args(args) -> StreamInfo | None:
    if not (args.url or args.mimetype or args.charset):
        return None
    return StreamInfo(
        url=args.url or None,
        mimetype=args.mimetype or None,
        charset=args.charset or None,
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--metadata", required=True)
    parser.add_argument("--error", required=True)
    parser.add_argument("--url", default="")
    parser.add_argument("--mimetype", default="")
    parser.add_argument("--charset", default="")
    args = parser.parse_args()

    try:
        text, title = _convert(args.file, _stream_info_from_args(args))
        if not text or not text.strip():
            raise EmptyContentError()
        encoded = text.encode("utf-8")
        max_output = int(os.getenv("CONVERSION_OUTPUT_MAX_MB", "100")) * 1024 * 1024
        if len(encoded) > max_output:
            raise ResourceLimitExceeded("转换结果超过大小限制")
        with Path(args.output).open("w", encoding="utf-8", newline="\n") as output:
            output.write(text)
        metadata = {"length": len(text), "bytes": len(encoded)}
        if title:
            metadata["title"] = title
        Path(args.metadata).write_text(
            json.dumps(metadata, ensure_ascii=False),
            encoding="utf-8",
        )
        return 0
    except Exception as exc:
        payload = describe_error(exc).to_dict()
        payload["error_type"] = type(exc).__name__
        # Kept in the internal worker error file for backend logging only;
        # never returned to end users.
        payload["detail"] = traceback.format_exc()[-8000:]
        Path(args.error).write_text(
            json.dumps(payload, ensure_ascii=False),
            encoding="utf-8",
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
