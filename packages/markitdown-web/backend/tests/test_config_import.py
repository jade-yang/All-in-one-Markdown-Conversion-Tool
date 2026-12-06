import os
import subprocess
import sys
from pathlib import Path


def test_config_import_does_not_create_database_directory(tmp_path):
    env = os.environ.copy()
    env["STORAGE_DIR"] = str(tmp_path)
    result = subprocess.run(
        [sys.executable, "-c", "import app.config"],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert not (tmp_path / "db").exists()
