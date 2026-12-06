"""File-only parser process used inside the network-isolated worker."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from markitdown import MarkItDown, ResourceLimitExceeded

from ..errors import public_error_message


def _convert(file_path: str) -> str:
    return MarkItDown().convert_local(file_path).text_content


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--metadata", required=True)
    parser.add_argument("--error", required=True)
    args = parser.parse_args()

    try:
        text = _convert(args.file)
        encoded = text.encode("utf-8")
        max_output = int(os.getenv("CONVERSION_OUTPUT_MAX_MB", "100")) * 1024 * 1024
        if len(encoded) > max_output:
            raise ResourceLimitExceeded("转换结果超过大小限制")
        with Path(args.output).open("w", encoding="utf-8", newline="\n") as output:
            output.write(text)
        Path(args.metadata).write_text(
            json.dumps({"length": len(text), "bytes": len(encoded)}),
            encoding="utf-8",
        )
        return 0
    except Exception as exc:
        message = public_error_message(exc)
        Path(args.error).write_text(
            json.dumps({"error": message, "error_type": type(exc).__name__}),
            encoding="utf-8",
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
