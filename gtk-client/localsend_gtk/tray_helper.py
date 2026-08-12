#!/usr/bin/env python3
"""Standalone system-tray helper process for LocalSend GTK.

Runs as a *separate* OS process from the main GTK4 application. The system
tray protocol on Linux (StatusNotifierItem, exposed here through
libayatana-appindicator/libappindicator) only has a GTK3 binding, and
GObject-Introspection refuses to load two versions of the same namespace
("Gtk" 3.0 and 4.0) in one process. Running the indicator in its own
process sidesteps that conflict entirely.

This script has no import dependency on the rest of localsend_gtk -- it
talks to the main application purely over the session D-Bus, invoking the
GActions ("toggle-window", "quit") the main app registers on itself. That
keeps it launchable regardless of how localsend_gtk itself was packaged
(.deb, AppImage, or a source checkout).

Usage: tray_helper.py <app-id> <icon-name> <title> [icon-theme-path]
"""
from __future__ import annotations

import importlib
import sys

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gio", "2.0")

AppIndicator3 = None
_last_error: Exception | None = None
for _candidate in ("AyatanaAppIndicator3", "AppIndicator3"):
    try:
        gi.require_version(_candidate, "0.1")
        AppIndicator3 = importlib.import_module(f"gi.repository.{_candidate}")
        break
    except (ValueError, ImportError) as exc:
        _last_error = exc

if AppIndicator3 is None:
    print(
        f"tray_helper: neither AyatanaAppIndicator3 nor AppIndicator3 is available "
        f"(install gir1.2-ayatanaappindicator3-0.1): {_last_error}",
        file=sys.stderr,
    )
    sys.exit(1)

from gi.repository import Gio, Gtk  # noqa: E402


def main() -> int:
    if len(sys.argv) < 4:
        print("usage: tray_helper.py <app-id> <icon-name> <title> [icon-theme-path]", file=sys.stderr)
        return 1

    app_id, icon_name, title = sys.argv[1], sys.argv[2], sys.argv[3]
    icon_theme_path = sys.argv[4] if len(sys.argv) > 4 else None
    object_path = "/" + app_id.replace(".", "/")

    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    actions = Gio.DBusActionGroup.get(bus, app_id, object_path)

    def call_action(name: str) -> None:
        actions.activate_action(name, None)

    indicator = AppIndicator3.Indicator.new(
        app_id, icon_name, AppIndicator3.IndicatorCategory.APPLICATION_STATUS
    )
    if icon_theme_path:
        indicator.set_icon_theme_path(icon_theme_path)
    indicator.set_title(title)
    indicator.set_status(AppIndicator3.IndicatorStatus.ACTIVE)

    menu = Gtk.Menu()

    toggle_item = Gtk.MenuItem(label="Megnyitás / elrejtés")
    toggle_item.connect("activate", lambda *_: call_action("toggle-window"))
    menu.append(toggle_item)

    menu.append(Gtk.SeparatorMenuItem())

    quit_item = Gtk.MenuItem(label="Kilépés")
    quit_item.connect("activate", lambda *_: call_action("quit"))
    menu.append(quit_item)

    menu.show_all()
    indicator.set_menu(menu)

    Gtk.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
