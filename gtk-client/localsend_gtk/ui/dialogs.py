from __future__ import annotations

from typing import Callable, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from ..models import TransferSession
from ..util import human_size


def show_incoming_request(parent: Gtk.Widget, session: TransferSession, on_decision: Callable[[bool], None]) -> None:
    files = list(session.files.values())
    total = human_size(session.total_size)

    if len(files) == 1 and files[0].is_text:
        body = files[0].preview or ""
        heading = f"{session.device.alias} szöveget küldött"
        dialog = Adw.AlertDialog(heading=heading, body=body[:2000])
    else:
        names = "\n".join(f"• {f.file_name} ({human_size(f.size)})" for f in files[:10])
        if len(files) > 10:
            names += f"\n… és még {len(files) - 10} fájl"
        dialog = Adw.AlertDialog(
            heading=f"{session.device.alias} {len(files)} fájlt szeretne küldeni",
            body=f"{names}\n\nÖsszesen: {total}",
        )

    dialog.add_response("decline", "Elutasítás")
    dialog.add_response("accept", "Elfogadás")
    dialog.set_response_appearance("accept", Adw.ResponseAppearance.SUGGESTED)
    dialog.set_default_response("accept")
    dialog.set_close_response("decline")

    def _on_response(_dialog, response: str) -> None:
        on_decision(response == "accept")

    dialog.connect("response", _on_response)
    dialog.present(parent)


def show_pin_prompt(parent: Gtk.Widget, device_alias: str, on_pin: Callable[[Optional[str]], None]) -> None:
    dialog = Adw.AlertDialog(
        heading="PIN kód szükséges",
        body=f"{device_alias} PIN-kóddal védi a fogadást. Add meg a kódot a küldéshez.",
    )
    entry = Gtk.PasswordEntry()
    entry.set_show_peek_icon(True)
    entry.set_margin_top(8)
    dialog.set_extra_child(entry)

    dialog.add_response("cancel", "Mégse")
    dialog.add_response("send", "Küldés")
    dialog.set_response_appearance("send", Adw.ResponseAppearance.SUGGESTED)
    dialog.set_default_response("send")
    dialog.set_close_response("cancel")

    def _on_response(_dialog, response: str) -> None:
        on_pin(entry.get_text() if response == "send" else None)

    dialog.connect("response", _on_response)
    dialog.present(parent)


def show_send_text_dialog(parent: Gtk.Widget, device_alias: str, on_text: Callable[[Optional[str]], None]) -> None:
    dialog = Adw.AlertDialog(
        heading=f"Szöveg küldése — {device_alias}",
        body="Írd be az elküldendő szöveget vagy hivatkozást.",
    )
    text_view = Gtk.TextView()
    text_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    scroller = Gtk.ScrolledWindow()
    scroller.set_min_content_height(120)
    scroller.set_child(text_view)
    scroller.set_margin_top(8)
    dialog.set_extra_child(scroller)

    dialog.add_response("cancel", "Mégse")
    dialog.add_response("send", "Küldés")
    dialog.set_response_appearance("send", Adw.ResponseAppearance.SUGGESTED)
    dialog.set_default_response("send")
    dialog.set_close_response("cancel")

    def _on_response(_dialog, response: str) -> None:
        if response == "send":
            buf = text_view.get_buffer()
            text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)
            on_text(text if text.strip() else None)
        else:
            on_text(None)

    dialog.connect("response", _on_response)
    dialog.present(parent)


def show_error(parent: Gtk.Widget, heading: str, body: str) -> None:
    dialog = Adw.AlertDialog(heading=heading, body=body)
    dialog.add_response("ok", "Rendben")
    dialog.set_default_response("ok")
    dialog.set_close_response("ok")
    dialog.present(parent)
