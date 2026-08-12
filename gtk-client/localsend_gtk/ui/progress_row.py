from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from ..models import SessionDirection, SessionStatus, TransferSession
from ..util import human_size

OnCancel = Callable[[str], None]

_STATUS_LABELS = {
    SessionStatus.WAITING_FOR_ACCEPT: "Várakozás a jóváhagyásra…",
    SessionStatus.IN_PROGRESS: "Folyamatban…",
    SessionStatus.FINISHED: "Kész",
    SessionStatus.FINISHED_WITH_ERRORS: "Kész (hibákkal)",
    SessionStatus.DECLINED: "Elutasítva",
    SessionStatus.CANCELLED: "Megszakítva",
    SessionStatus.FAILED: "Sikertelen",
}


class SessionRow(Adw.ActionRow):
    def __init__(self, session: TransferSession, on_cancel: OnCancel):
        super().__init__()
        # Keep the object itself, not a copy of its session_id: the manager
        # mutates `session.session_id` in place once an outgoing transfer's
        # placeholder id is replaced by the real, server-assigned id, so
        # reading it fresh here (rather than snapshotting a stale string) is
        # what keeps the cancel button targeting the right transfer.
        self._session = session
        self._on_cancel = on_cancel

        arrow = "→" if session.direction == SessionDirection.SEND else "←"
        self.set_title(f"{arrow} {session.device.alias}")

        self._progress = Gtk.ProgressBar()
        self._progress.set_valign(Gtk.Align.CENTER)
        self._progress.set_size_request(120, -1)

        self._cancel_button = Gtk.Button.new_from_icon_name("process-stop-symbolic")
        self._cancel_button.add_css_class("flat")
        self._cancel_button.set_valign(Gtk.Align.CENTER)
        self._cancel_button.set_tooltip_text("Megszakítás")
        self._cancel_button.connect("clicked", lambda *_: self._on_cancel(self._session.session_id))

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        box.append(self._progress)
        box.append(self._cancel_button)
        self.add_suffix(box)

        self.update(session)

    def update(self, session: TransferSession) -> None:
        total = session.total_size or 1
        fraction = min(1.0, session.bytes_transferred / total)
        self._progress.set_fraction(fraction)

        file_count = len(session.files)
        status_text = _STATUS_LABELS.get(session.status, session.status.value)
        self.set_subtitle(
            f"{status_text} — {human_size(session.bytes_transferred)} / {human_size(session.total_size)} "
            f"({file_count} fájl)"
        )

        active = session.status in (SessionStatus.WAITING_FOR_ACCEPT, SessionStatus.IN_PROGRESS)
        self._cancel_button.set_visible(active and session.direction == SessionDirection.SEND)
        self._progress.set_visible(active)
