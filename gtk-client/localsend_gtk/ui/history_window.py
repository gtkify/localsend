from __future__ import annotations

import datetime

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, Gtk

from ..storage.history import History
from ..util import human_size


def open_history_dialog(parent: Gtk.Widget, history: History) -> None:
    dialog = Adw.Dialog()
    dialog.set_title("Előzmények")
    dialog.set_content_width(480)
    dialog.set_content_height(560)

    toolbar_view = Adw.ToolbarView()
    toolbar_view.add_top_bar(Adw.HeaderBar())

    entries = history.all()
    if not entries:
        status = Adw.StatusPage(
            title="Nincs előzmény",
            description="Az ide fogadott fájlok itt fognak megjelenni.",
            icon_name="document-open-recent-symbolic",
        )
        toolbar_view.set_content(status)
    else:
        listbox = Gtk.ListBox()
        listbox.add_css_class("boxed-list")
        listbox.set_margin_top(12)
        listbox.set_margin_bottom(12)
        listbox.set_margin_start(12)
        listbox.set_margin_end(12)
        listbox.set_selection_mode(Gtk.SelectionMode.NONE)

        for entry in entries:
            when = datetime.datetime.fromtimestamp(entry.received_at).strftime("%Y-%m-%d %H:%M")
            row = Adw.ActionRow()
            row.set_title(entry.file_name)
            row.set_subtitle(f"{entry.sender_alias} • {human_size(entry.size)} • {when}")
            row.set_icon_name("text-x-generic-symbolic" if entry.is_text else "document-symbolic")

            open_button = Gtk.Button.new_from_icon_name("folder-open-symbolic")
            open_button.add_css_class("flat")
            open_button.set_valign(Gtk.Align.CENTER)
            open_button.set_tooltip_text("Mappa megnyitása")
            open_button.connect("clicked", lambda _b, path=entry.save_path: _open_containing_folder(path))
            row.add_suffix(open_button)

            listbox.append(row)

        scroller = Gtk.ScrolledWindow()
        scroller.set_child(listbox)
        toolbar_view.set_content(scroller)

    dialog.set_child(toolbar_view)
    dialog.present(parent)


def _open_containing_folder(path: str) -> None:
    launcher = Gtk.FileLauncher(file=Gio.File.new_for_path(path))
    launcher.open_containing_folder(None, None, None)
