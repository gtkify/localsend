"""XDG autostart entry (~/.config/autostart) so the app can launch at login,
hidden in the tray."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from ..constants import APP_NAME

_AUTOSTART_DIR = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config")) / "autostart"
_AUTOSTART_FILE = _AUTOSTART_DIR / "org.localsend.gtk.desktop"


def _resolve_exec() -> str:
    # Prefer the currently running executable's own identity so the
    # autostart entry keeps working regardless of how the app was
    # installed (.deb -> "localsend-gtk" on PATH, AppImage -> $APPIMAGE,
    # running from a source checkout -> the current interpreter module).
    appimage = os.environ.get("APPIMAGE")
    if appimage:
        return f'"{appimage}" --hidden'
    which = shutil.which("localsend-gtk")
    if which:
        return f"{which} --hidden"
    return f'"{sys.executable}" -m localsend_gtk --hidden'


def is_enabled() -> bool:
    return _AUTOSTART_FILE.exists()


def enable() -> None:
    _AUTOSTART_DIR.mkdir(parents=True, exist_ok=True)
    content = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={APP_NAME}\n"
        f"Exec={_resolve_exec()}\n"
        "Icon=org.localsend.gtk\n"
        "Terminal=false\n"
        "NoDisplay=false\n"
        "X-GNOME-Autostart-enabled=true\n"
    )
    _AUTOSTART_FILE.write_text(content)


def disable() -> None:
    _AUTOSTART_FILE.unlink(missing_ok=True)
