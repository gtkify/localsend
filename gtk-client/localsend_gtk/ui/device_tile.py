from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
from gi.repository import Adw, Gdk, Gtk, Pango

from ..models import Device
from ..util import device_type_icon_name

OnActivate = Callable[[Device], None]
OnFilesDropped = Callable[[Device, list[str]], None]
OnToggleFavorite = Callable[[Device], None]
OnSendText = Callable[[Device], None]


class DeviceTile(Gtk.FlowBoxChild):
    def __init__(
        self,
        device: Device,
        is_favorite: bool,
        on_activate: OnActivate,
        on_files_dropped: OnFilesDropped,
        on_toggle_favorite: OnToggleFavorite,
        on_send_text: OnSendText,
    ):
        super().__init__()
        self.device = device
        self._on_activate = on_activate
        self._on_files_dropped = on_files_dropped
        self._on_toggle_favorite = on_toggle_favorite
        self._on_send_text = on_send_text

        overlay = Gtk.Overlay()

        button = Gtk.Button()
        button.add_css_class("card")
        button.set_size_request(140, 120)
        button.set_tooltip_text("Kattints: fájlküldés — jobb klikk: szöveg küldése")
        button.connect("clicked", lambda *_: self._on_activate(self.device))

        right_click = Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY)
        right_click.connect("pressed", lambda *_: self._on_send_text(self.device))
        button.add_controller(right_click)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_valign(Gtk.Align.CENTER)
        box.set_margin_top(12)
        box.set_margin_bottom(12)
        box.set_margin_start(8)
        box.set_margin_end(8)

        avatar = Adw.Avatar(size=48, text=device.alias, show_initials=True)
        icon_name = device_type_icon_name(device.device_type.value)
        avatar.set_icon_name(icon_name)
        box.append(avatar)

        name_label = Gtk.Label(label=device.alias)
        name_label.add_css_class("heading")
        name_label.set_ellipsize(Pango.EllipsizeMode.END)
        name_label.set_max_width_chars(16)
        box.append(name_label)

        subtitle = device.device_model or device.device_type.value.title()
        sub_label = Gtk.Label(label=subtitle)
        sub_label.add_css_class("dim-label")
        sub_label.add_css_class("caption")
        sub_label.set_ellipsize(Pango.EllipsizeMode.END)
        sub_label.set_max_width_chars(18)
        box.append(sub_label)

        button.set_child(box)
        overlay.set_child(button)

        self._fav_button = Gtk.ToggleButton()
        self._fav_button.add_css_class("flat")
        self._fav_button.add_css_class("circular")
        self._fav_button.set_halign(Gtk.Align.END)
        self._fav_button.set_valign(Gtk.Align.START)
        self._fav_button.set_margin_top(4)
        self._fav_button.set_margin_end(4)
        self._fav_button.set_icon_name("starred-symbolic" if is_favorite else "non-starred-symbolic")
        self._fav_button.set_active(is_favorite)
        self._fav_button.connect("toggled", self._on_fav_toggled)
        overlay.add_overlay(self._fav_button)

        drop_target = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop_target.connect("drop", self._on_drop)
        button.add_controller(drop_target)

        self.set_child(overlay)

    def _on_fav_toggled(self, button: Gtk.ToggleButton) -> None:
        active = button.get_active()
        button.set_icon_name("starred-symbolic" if active else "non-starred-symbolic")
        self._on_toggle_favorite(self.device)

    def _on_drop(self, drop_target: Gtk.DropTarget, value, x: float, y: float) -> bool:
        file_list: Gdk.FileList = value
        paths = [f.get_path() for f in file_list.get_files() if f.get_path()]
        if paths:
            self._on_files_dropped(self.device, paths)
            return True
        return False

    def update_favorite(self, is_favorite: bool) -> None:
        self._fav_button.set_active(is_favorite)
        self._fav_button.set_icon_name("starred-symbolic" if is_favorite else "non-starred-symbolic")
