from __future__ import annotations

import logging
import subprocess
import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib

from .constants import APP_ID, APP_NAME
from .storage.history import History
from .storage.settings import Settings
from .transfer.manager import TransferManager
from .ui.window import LocalSendWindow

log = logging.getLogger(__name__)

_TRAY_ICON_NAME = "org.localsend.gtk"


class LocalSendApplication(Adw.Application):
    def __init__(self, start_hidden: bool = False):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        GLib.set_application_name(APP_NAME)

        self.settings = Settings.load()
        self.history = History()
        self.manager = TransferManager(self.settings, self.history)
        self._window: LocalSendWindow | None = None
        self._start_hidden = start_hidden

        self._tray_process: subprocess.Popen | None = None
        self._held = False

        self._apply_theme()

        self.add_main_option(
            "verbose", ord("v"), GLib.OptionFlags.NONE, GLib.OptionArg.NONE,
            "Verbose (debug) logging", None,
        )

    def _apply_theme(self) -> None:
        style_manager = Adw.StyleManager.get_default()
        mapping = {
            "system": Adw.ColorScheme.DEFAULT,
            "light": Adw.ColorScheme.FORCE_LIGHT,
            "dark": Adw.ColorScheme.FORCE_DARK,
        }
        style_manager.set_color_scheme(mapping.get(self.settings.theme, Adw.ColorScheme.DEFAULT))

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        self.manager.start()
        self._setup_app_actions()
        self.apply_background_mode()

    def do_activate(self) -> None:
        if self._window is None:
            self._window = LocalSendWindow(application=self, manager=self.manager, settings=self.settings)
            if self._start_hidden and self.settings.minimize_to_background:
                self._start_hidden = False
                return
        self._window.present()

    def do_shutdown(self) -> None:
        self._stop_tray_helper()
        self.manager.stop()
        Adw.Application.do_shutdown(self)

    # -- app-level actions (reachable even with no window shown, e.g. from
    #    the tray helper process over D-Bus) --------------------------------

    def _setup_app_actions(self) -> None:
        toggle_action = Gio.SimpleAction.new("toggle-window", None)
        toggle_action.connect("activate", lambda *_: self._toggle_window())
        self.add_action(toggle_action)

        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", lambda *_: self.quit())
        self.add_action(quit_action)

    def _toggle_window(self) -> None:
        if self._window is None:
            self.do_activate()
            return
        if self._window.get_visible():
            self._window.hide()
        else:
            self._window.present()

    # -- background/tray mode -----------------------------------------------

    def apply_background_mode(self) -> None:
        """Sync hold()/tray-helper state to settings.minimize_to_background.

        Called once at startup and again whenever the preference is toggled
        live, so it must be idempotent in both directions.
        """
        enabled = self.settings.minimize_to_background
        if enabled and not self._held:
            self.hold()
            self._held = True
            self._start_tray_helper()
        elif not enabled and self._held:
            self._stop_tray_helper()
            self.release()
            self._held = False

    def _start_tray_helper(self) -> None:
        if self._tray_process is not None:
            return
        helper_path = Path(__file__).with_name("tray_helper.py")
        icon_dir = Path(__file__).parent / "data" / "icons"
        try:
            self._tray_process = subprocess.Popen(
                [sys.executable, str(helper_path), APP_ID, _TRAY_ICON_NAME, APP_NAME, str(icon_dir)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
        except OSError as exc:
            log.warning("Failed to start tray helper: %s", exc)
            self._tray_process = None
            return
        GLib.timeout_add(1000, self._check_tray_helper_alive)

    def _check_tray_helper_alive(self) -> bool:
        process = self._tray_process
        if process is not None and process.poll() is not None:
            stderr = process.stderr.read().decode("utf-8", "replace") if process.stderr else ""
            log.warning("Tray helper exited early (code %s): %s", process.returncode, stderr.strip())
            self._tray_process = None
            if self._window is not None:
                self._window.notify_tray_unavailable()
        return False

    def _stop_tray_helper(self) -> None:
        process = self._tray_process
        self._tray_process = None
        if process is None:
            return
        try:
            process.terminate()
            process.wait(timeout=2)
        except Exception:
            try:
                process.kill()
            except Exception:
                pass
