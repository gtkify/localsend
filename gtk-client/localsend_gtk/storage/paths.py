"""XDG base directory helpers (no GTK dependency, so this module is easy to
unit-test without a display)."""
from __future__ import annotations

import os
from pathlib import Path

from ..constants import CONFIG_DIR_NAME


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    path = Path(base) / CONFIG_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def data_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    path = Path(base) / CONFIG_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_receive_dir() -> Path:
    downloads = os.environ.get("XDG_DOWNLOAD_DIR")
    if downloads and Path(downloads).is_dir():
        base = Path(downloads)
    else:
        base = Path.home() / "Downloads"
    path = base / "LocalSend"
    path.mkdir(parents=True, exist_ok=True)
    return path
