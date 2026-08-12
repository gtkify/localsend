from __future__ import annotations

import mimetypes
import uuid
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk

from ..constants import APP_NAME
from ..models import Device, FileItem
from ..storage.settings import Settings
from ..transfer.manager import TransferManager
from .device_tile import DeviceTile
from .dialogs import show_error, show_incoming_request, show_pin_prompt, show_send_text_dialog
from .history_window import open_history_dialog
from .preferences_window import open_preferences
from .progress_row import SessionRow

_ROW_LINGER_SECONDS = 6


class LocalSendWindow(Adw.ApplicationWindow):
    def __init__(self, application: Adw.Application, manager: TransferManager, settings: Settings):
        super().__init__(application=application, title=APP_NAME, default_width=780, default_height=580)
        self.manager = manager
        self.settings = settings

        self._device_tiles: dict[str, DeviceTile] = {}
        self._session_rows: dict[int, SessionRow] = {}  # keyed by id(session), see _register_session_row

        toolbar_view = Adw.ToolbarView()
        toolbar_view.add_top_bar(self._build_header())

        self._toast_overlay = Adw.ToastOverlay()
        self._toast_overlay.set_child(self._build_content())
        toolbar_view.set_content(self._toast_overlay)

        self.set_content(toolbar_view)

        self._setup_actions()
        self._connect_manager_signals()
        self.connect("close-request", self._on_close_request)

        for device in manager.list_devices():
            self._add_device_tile(device)

    def _on_close_request(self, *_args) -> bool:
        if self.settings.minimize_to_background:
            self.hide()
            return True  # keep the app (and its background transfers) running
        return False

    def notify_tray_unavailable(self) -> None:
        self._toast_overlay.add_toast(
            Adw.Toast(
                title="Tálcaikon nem indítható — telepítsd: gir1.2-ayatanaappindicator3-0.1 gir1.2-gtk-3.0",
                timeout=8,
            )
        )

    # -- layout ----------------------------------------------------------

    def _build_header(self) -> Adw.HeaderBar:
        header = Adw.HeaderBar()
        header.set_title_widget(
            Adw.WindowTitle(title=APP_NAME, subtitle=f"{self.settings.alias}")
        )

        refresh_button = Gtk.Button.new_from_icon_name("view-refresh-symbolic")
        refresh_button.set_tooltip_text("Eszközök keresése")
        refresh_button.connect("clicked", lambda *_: self.manager.refresh())
        header.pack_start(refresh_button)

        history_button = Gtk.Button.new_from_icon_name("document-open-recent-symbolic")
        history_button.set_tooltip_text("Előzmények")
        history_button.connect("clicked", lambda *_: open_history_dialog(self, self.manager.history))
        header.pack_end(history_button)

        menu_button = Gtk.MenuButton()
        menu_button.set_icon_name("open-menu-symbolic")
        menu = Gio.Menu()
        menu.append("Beállítások", "win.preferences")
        menu.append("Névjegy", "win.about")
        menu.append("Kilépés", "win.quit")
        menu_button.set_menu_model(menu)
        header.pack_end(menu_button)

        return header

    def _build_content(self) -> Gtk.Widget:
        self._flow_box = Gtk.FlowBox()
        self._flow_box.set_valign(Gtk.Align.START)
        self._flow_box.set_max_children_per_line(6)
        self._flow_box.set_min_children_per_line(2)
        self._flow_box.set_selection_mode(Gtk.SelectionMode.NONE)
        self._flow_box.set_row_spacing(12)
        self._flow_box.set_column_spacing(12)
        self._flow_box.set_margin_top(16)
        self._flow_box.set_margin_bottom(16)
        self._flow_box.set_margin_start(16)
        self._flow_box.set_margin_end(16)

        devices_scroller = Gtk.ScrolledWindow()
        devices_scroller.set_child(self._flow_box)
        devices_scroller.set_vexpand(True)

        self._empty_status = Adw.StatusPage(
            title="Nincs elérhető eszköz",
            description=(
                "Győződj meg róla, hogy a másik eszközön is fut a LocalSend "
                "(vagy egy hivatalos kliens), és ugyanazon a helyi hálózaton vagytok."
            ),
            icon_name="network-wireless-symbolic",
        )

        self._content_stack = Gtk.Stack()
        self._content_stack.add_named(self._empty_status, "empty")
        self._content_stack.add_named(devices_scroller, "devices")
        self._content_stack.set_visible_child_name("empty")

        self._transfers_listbox = Gtk.ListBox()
        self._transfers_listbox.add_css_class("boxed-list")
        self._transfers_listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self._transfers_listbox.set_margin_start(12)
        self._transfers_listbox.set_margin_end(12)
        self._transfers_listbox.set_margin_bottom(12)
        self._transfers_listbox.set_margin_top(4)

        transfers_scroller = Gtk.ScrolledWindow()
        transfers_scroller.set_child(self._transfers_listbox)
        transfers_scroller.set_max_content_height(220)
        transfers_scroller.set_propagate_natural_height(True)
        transfers_scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        self._transfers_revealer = Gtk.Revealer()
        self._transfers_revealer.set_child(transfers_scroller)
        self._transfers_revealer.set_reveal_child(False)
        self._transfers_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_UP)

        main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        main_box.append(self._content_stack)
        main_box.append(Gtk.Separator())
        main_box.append(self._transfers_revealer)
        return main_box

    def _setup_actions(self) -> None:
        prefs_action = Gio.SimpleAction.new("preferences", None)
        prefs_action.connect(
            "activate", lambda *_: open_preferences(self, self.settings, self.manager, self.get_application())
        )
        self.add_action(prefs_action)

        about_action = Gio.SimpleAction.new("about", None)
        about_action.connect("activate", lambda *_: self._show_about())
        self.add_action(about_action)

        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", lambda *_: self.get_application().quit())
        self.add_action(quit_action)

    def _show_about(self) -> None:
        about = Adw.AboutDialog(
            application_name=APP_NAME,
            version="0.1.0",
            developer_name="LocalSend GTK contributors",
            license_type=Gtk.License.APACHE_2_0,
            comments="Nem hivatalos, natív GTK4/libadwaita LocalSend-kliens Linuxra.",
            website="https://localsend.org",
            issue_url="https://github.com/localsend/localsend",
        )
        about.present(self)

    # -- manager signal wiring -------------------------------------------

    def _connect_manager_signals(self) -> None:
        self.manager.connect("device-added", lambda _m, d: self._add_device_tile(d))
        self.manager.connect("device-updated", lambda _m, d: self._update_device_tile(d))
        self.manager.connect("device-removed", lambda _m, fp: self._remove_device_tile(fp))
        self.manager.connect("incoming-request", lambda _m, s: self._on_incoming_request(s))
        self.manager.connect("pin-required", lambda _m, s: self._on_pin_required(s))
        self.manager.connect("session-progress", lambda _m, s: self._on_session_update(s))
        self.manager.connect("session-finished", lambda _m, s: self._on_session_update(s, finished=True))
        self.manager.connect("toast", lambda _m, msg: self._toast_overlay.add_toast(Adw.Toast(title=msg)))

    # -- device grid -------------------------------------------------------

    def _add_device_tile(self, device: Device) -> None:
        if device.key in self._device_tiles:
            self._update_device_tile(device)
            return
        tile = DeviceTile(
            device,
            self.settings.is_favorite(device.key),
            self._open_send_chooser,
            self._on_files_dropped,
            self._on_toggle_favorite,
            self._open_send_text_dialog,
        )
        self._device_tiles[device.key] = tile
        self._flow_box.append(tile)
        self._content_stack.set_visible_child_name("devices")

    def _update_device_tile(self, device: Device) -> None:
        tile = self._device_tiles.get(device.key)
        if tile is None:
            self._add_device_tile(device)
            return
        tile.device = device

    def _remove_device_tile(self, fingerprint: str) -> None:
        tile = self._device_tiles.pop(fingerprint, None)
        if tile is not None:
            self._flow_box.remove(tile)
        if not self._device_tiles:
            self._content_stack.set_visible_child_name("empty")

    def _on_toggle_favorite(self, device: Device) -> None:
        self.settings.toggle_favorite(device.key)

    # -- sending -----------------------------------------------------------

    def _open_send_chooser(self, device: Device) -> None:
        file_dialog = Gtk.FileDialog()

        def on_files_selected(source: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
            try:
                files = source.open_multiple_finish(result)
            except GLib.Error:
                return
            paths = [f.get_path() for f in files if f.get_path()]
            if paths:
                self._start_send(device, paths)

        file_dialog.open_multiple(self, None, on_files_selected)

    def _open_send_text_dialog(self, device: Device) -> None:
        show_send_text_dialog(self, device.alias, lambda text: self._send_text(device, text))

    def _send_text(self, device: Device, text: str | None) -> None:
        if not text:
            return
        session = self.manager.send_text(device, text)
        self._register_session_row(session)

    def _on_files_dropped(self, device: Device, paths: list[str]) -> None:
        self._start_send(device, paths)

    def _start_send(self, device: Device, paths: list[str]) -> None:
        items = []
        for path_str in paths:
            path = Path(path_str)
            if not path.is_file():
                continue
            mime, _ = mimetypes.guess_type(path_str)
            items.append(
                FileItem(
                    id=str(uuid.uuid4()),
                    file_name=path.name,
                    size=path.stat().st_size,
                    file_type=mime or "application/octet-stream",
                    path=str(path),
                )
            )
        if not items:
            return
        session = self.manager.send_files(device, items)
        self._register_session_row(session)

    # -- incoming requests / pin prompts ------------------------------------

    def _on_incoming_request(self, session) -> None:
        show_incoming_request(self, session, lambda accept: self.manager.respond_incoming(session.session_id, accept))

    def _on_pin_required(self, session) -> None:
        show_pin_prompt(self, session.device.alias, lambda pin: self._answer_pin(session, pin))

    def _answer_pin(self, session, pin: str | None) -> None:
        if pin:
            self.manager.answer_pin_request(session.session_id, pin)
        else:
            self.manager.cancel_session(session.session_id)

    # -- transfer progress panel --------------------------------------------

    def _register_session_row(self, session) -> None:
        # Keyed by object identity, not session.session_id: the manager
        # rewrites that field in place once an outgoing transfer gets its
        # real, server-assigned session id (see TransferManager._send_worker),
        # so a string key taken at registration time would go stale and
        # later progress/finish signals would silently create a duplicate
        # row instead of updating this one.
        key = id(session)
        if key in self._session_rows:
            return
        row = SessionRow(session, self._on_cancel_session)
        self._session_rows[key] = row
        self._transfers_listbox.append(row)
        self._transfers_revealer.set_reveal_child(True)

    def _on_session_update(self, session, finished: bool = False) -> None:
        key = id(session)
        row = self._session_rows.get(key)
        if row is None:
            self._register_session_row(session)
        else:
            row.update(session)
        if finished:
            GLib.timeout_add_seconds(_ROW_LINGER_SECONDS, lambda: self._remove_session_row(key))

    def _remove_session_row(self, key: int) -> bool:
        row = self._session_rows.pop(key, None)
        if row is not None:
            self._transfers_listbox.remove(row)
        if not self._session_rows:
            self._transfers_revealer.set_reveal_child(False)
        return False

    def _on_cancel_session(self, session_id: str) -> None:
        self.manager.cancel_session(session_id)
