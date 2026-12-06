"""Filesystem hardening for locally persisted conversion data."""

from __future__ import annotations

import os
from pathlib import Path


def harden_private_directory(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        return
    os.chmod(path, 0o700)


def harden_private_file(path: Path) -> None:
    harden_private_directory(path.parent)
    if os.name == "nt":
        return
    path.touch(exist_ok=True)
    os.chmod(path, 0o600)


def harden_existing_private_file(path: Path) -> None:
    if os.name == "nt" or not path.exists():
        return
    os.chmod(path, 0o600)
