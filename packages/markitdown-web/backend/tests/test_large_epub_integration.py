"""Integration smoke test for the large-EPUB fix.

Builds a ~large EPUB, runs convert_service.convert_file in an asyncio loop,
then verifies:
  1. the result file is written to disk,
  2. the DB stores only a bounded preview (not the whole markdown),
  3. the content endpoint returns bounded slices.
Uses temporary storage dirs so the real storage is untouched.
"""
import asyncio
import os
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from app.services.convert_service import convert_service
from app.services import convert_service as convert_service_module
from app.services.conversion_worker_server import _run_conversion
from app.db import database as db_mod
from app.api import convert as convert_mod
from app.security import AuthContext

PRINCIPAL = AuthContext(
    session_id="session",
    user_id="user-1",
    email="user@example.com",
    display_name="User",
    tenant_id="tenant-1",
    tenant_name="Workspace",
    role="owner",
)


def build_epub(path: Path, n_chapters=40):
    container = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>"""

    items = [
        f'<item id="c{i}" href="ch{i}.xhtml" media-type="application/xhtml+xml"/>'
        for i in range(n_chapters)
    ]
    spine = [f'<itemref idref="c{i}"/>' for i in range(n_chapters)]

    opf = f"""<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" unique-identifier="uid" version="3.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:title>Big EPUB</dc:title><dc:creator>Repro</dc:creator><dc:language>en</dc:language>
    <dc:identifier id="uid">repro-1</dc:identifier>
  </metadata>
  <manifest>{chr(10).join(items)}</manifest>
  <spine>{chr(10).join(spine)}</spine>
</package>"""

    filler = [
        "conversion",
        "markdown",
        "text",
        "document",
        "chapter",
        "paragraph",
        "reader",
    ]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", container)
        z.writestr("OEBPS/content.opf", opf)
        for i in range(n_chapters):
            paras = "\n".join(
                f"<p>{' '.join(filler[(i + k) % len(filler)] for k in range(300))}</p>"
                for j in range(30)
            )
            body = (
                f'<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Ch {i}</title></head>'
                f"<body><h1>Chapter {i}</h1>{paras}</body></html>"
            )
            z.writestr(f"OEBPS/ch{i}.xhtml", body)


class LargeEpubIntegrationTest(unittest.TestCase):
    def test_large_epub_conversion_and_pagination(self):
        with tempfile.TemporaryDirectory() as tmp:
            upload = Path(tmp) / "uploads"
            results = Path(tmp) / "results"
            upload.mkdir()
            results.mkdir()
            db_path = Path(tmp) / "db" / "smoke.db"

            epub = upload / "book.epub"
            build_epub(epub, n_chapters=40)

            task_id = "smoke-task-1"

            async def run_sandbox_parser(job_task_id, file_path):
                output = results / f"{job_task_id}.md"
                metadata = await asyncio.to_thread(
                    _run_conversion, job_task_id, file_path, output
                )
                return output, metadata["length"]

            with (
                patch.object(convert_mod, "RESULTS_DIR", results),
                patch.object(db_mod, "DATABASE_PATH", db_path),
                patch.object(convert_mod, "UPLOAD_DIR", upload),
                patch("app.services.convert_service.RESULTS_DIR", results),
                patch.object(
                    convert_service_module.conversion_worker_client,
                    "convert",
                    side_effect=run_sandbox_parser,
                ),
            ):
                db_mod.init_db()
                asyncio.run(
                    convert_service.convert_file(
                        file_path=epub,
                        original_filename="book.epub",
                        task_id=task_id,
                        file_size=epub.stat().st_size,
                        tenant_id=PRINCIPAL.tenant_id,
                        created_by=PRINCIPAL.user_id,
                        client_ip="127.0.0.1",
                    )
                )

                # 1. Result file written to disk
                result_file = results / f"{task_id}.md"
                self.assertTrue(result_file.exists(), "result file should exist")
                full_text = result_file.read_text(encoding="utf-8")
                self.assertGreater(len(full_text), 0)

                # 2. DB stores only a bounded preview
                conn = db_mod.get_db()
                row = conn.execute(
                    "SELECT status, markdown_full, markdown_preview, markdown_length FROM conversions WHERE task_id=?",
                    (task_id,),
                ).fetchone()
                conn.close()
                self.assertEqual(row["status"], "completed")
                self.assertIsNone(row["markdown_full"], "markdown_full should be NULL")
                self.assertIsNotNone(row["markdown_preview"])
                self.assertLessEqual(
                    len(row["markdown_preview"]), db_mod.RESULT_PREVIEW_LIMIT
                )
                self.assertEqual(row["markdown_length"], len(full_text))

                # 3. Content endpoint returns bounded slices
                from starlette.requests import Request

                req = Request(
                    {
                        "type": "http",
                        "method": "GET",
                        "path": "/api/v1/convert/x/content",
                        "raw_path": b"/api/v1/convert/x/content",
                        "query_string": b"",
                        "headers": [],
                        "client": ("127.0.0.1", 50000),
                        "server": ("127.0.0.1", 8000),
                        "scheme": "http",
                        "state": {"auth": PRINCIPAL},
                    }
                )
                first = convert_mod.get_content_slice(
                    req, task_id, offset=0, limit=1000, principal=PRINCIPAL
                )
                self.assertEqual(first["total"], len(full_text))
                self.assertEqual(first["content"], full_text[:1000])

                second = convert_mod.get_content_slice(
                    req, task_id, offset=1000, limit=1000, principal=PRINCIPAL
                )
                self.assertEqual(second["content"], full_text[1000:2000])

                # Verify the DB preview matches the file prefix (bounded)
                self.assertEqual(first["content"], row["markdown_preview"][:1000])


if __name__ == "__main__":
    unittest.main(verbosity=2)
