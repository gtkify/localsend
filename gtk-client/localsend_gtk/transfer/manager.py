"""Central coordinator wiring discovery, the HTTP server (receiving) and the
HTTP client (sending) together, and exposing GObject signals the UI reacts
to.

Everything that touches the network runs on background threads (the HTTP
server is `ThreadingHTTPServer`-based, discovery has its own listener/
announcer threads, and each outgoing transfer gets its own worker thread).
Shared state (`self.devices`, `self.sessions`, ...) is guarded by `self._lock`
and every GObject signal is emitted from the GLib main loop via
`GLib.idle_add`, since GTK widgets may only be touched from there.
"""
from __future__ import annotations

import logging
import os
import ssl
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

import gi

gi.require_version("GLib", "2.0")
from gi.repository import GLib, GObject

from ..constants import DEVICE_TIMEOUT_SECONDS, PROTOCOL_HTTPS, TEXT_MIME_TYPE
from ..identity import Identity
from ..models import (
    Device,
    DeviceType,
    FileItem,
    FileTransferStatus,
    SessionDirection,
    SessionStatus,
    TransferSession,
)
from ..net import http_client
from ..net.discovery import Discovery
from ..net.http_server import LocalSendHTTPServer, create_server
from ..storage.history import History, HistoryEntry
from ..storage.settings import Settings

log = logging.getLogger(__name__)

_INCOMING_DECISION_TIMEOUT = 120
_PIN_PROMPT_TIMEOUT = 120


class TransferManager(GObject.Object):
    __gsignals__ = {
        "device-added": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "device-updated": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "device-removed": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "incoming-request": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "pin-required": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "session-progress": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "session-finished": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "toast": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
    }

    def __init__(self, settings: Settings, history: History):
        super().__init__()
        self.settings = settings
        self.history = history
        self.identity = Identity(settings)

        self._lock = threading.RLock()
        self.devices: dict[str, Device] = {}
        self.sessions: dict[str, TransferSession] = {}
        self._decision_events: dict[str, tuple[threading.Event, dict]] = {}
        self._outgoing_by_remote_session: dict[str, TransferSession] = {}
        self._reserved_paths: set[Path] = set()

        self.discovery: Optional[Discovery] = None
        self.server: Optional[LocalSendHTTPServer] = None
        self._server_thread: Optional[threading.Thread] = None

    # -- lifecycle -------------------------------------------------------

    def start(self) -> None:
        self._start_server()
        self._start_discovery()
        GLib.timeout_add_seconds(4, self._prune_devices)
        GLib.timeout_add(300, self._tick)

    def stop(self) -> None:
        if self.discovery:
            self.discovery.stop()
        if self.server:
            self.server.shutdown()
            self.server.server_close()

    def restart_networking(self) -> None:
        """Call after the port or protocol setting changes."""
        self.stop()
        self._start_server()
        self._start_discovery()
        self.emit("toast", "Hálózati beállítások újraindítva")

    def _start_discovery(self) -> None:
        self.discovery = Discovery(
            self.settings.multicast_group, self.settings.port, self.identity.to_self_info
        )
        self.discovery.set_on_message(self._on_discovery_message)
        self.discovery.start()

    def _start_server(self) -> None:
        ssl_context = None
        if self.settings.protocol == PROTOCOL_HTTPS:
            ssl_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ssl_context.load_cert_chain(
                str(self.identity.certificate.cert_pem_path),
                str(self.identity.certificate.key_pem_path),
            )
            ssl_context.verify_mode = ssl.CERT_NONE
        self.server = create_server("0.0.0.0", self.settings.port, self, ssl_context)
        self._server_thread = threading.Thread(
            target=self.server.serve_forever, daemon=True, name="localsend-http-server"
        )
        self._server_thread.start()

    def refresh(self) -> None:
        if self.discovery:
            self.discovery.announce_now()

    # -- discovery ---------------------------------------------------------

    def _on_discovery_message(self, ip: str, message: dict) -> None:
        self._register_device(ip, message)

    def _register_device(self, ip: str, info: dict) -> None:
        fingerprint = info.get("fingerprint")
        if not fingerprint:
            return
        device = Device(
            alias=info.get("alias", "Ismeretlen eszköz"),
            ip=ip,
            port=int(info.get("port", self.settings.port)),
            protocol=info.get("protocol", PROTOCOL_HTTPS),
            fingerprint=fingerprint,
            version=info.get("version", "2.1"),
            device_model=info.get("deviceModel"),
            device_type=DeviceType.from_wire(info.get("deviceType")),
            download_api=bool(info.get("download", False)),
        )
        with self._lock:
            is_new = fingerprint not in self.devices
            self.devices[fingerprint] = device
        GLib.idle_add(self._emit_device_seen, device, is_new)

    def _emit_device_seen(self, device: Device, is_new: bool) -> bool:
        self.emit("device-added" if is_new else "device-updated", device)
        return False

    def _prune_devices(self) -> bool:
        now = time.time()
        removed = []
        with self._lock:
            for fp, dev in list(self.devices.items()):
                stale = now - dev.last_seen > DEVICE_TIMEOUT_SECONDS
                if stale and not self.settings.is_favorite(fp):
                    del self.devices[fp]
                    removed.append(fp)
        for fp in removed:
            self.emit("device-removed", fp)
        return True

    def list_devices(self) -> list[Device]:
        with self._lock:
            return sorted(self.devices.values(), key=lambda d: d.alias.lower())

    # -- ServerDelegate protocol (called from HTTP server worker threads) --

    def get_identity(self) -> dict:
        return self.identity.to_identity_dto()

    def get_required_pin(self) -> Optional[str]:
        return self.settings.pin or None

    def on_register(self, ip: str, info: dict) -> None:
        self._register_device(ip, info)

    def on_prepare_upload(
        self,
        session_id: str,
        ip: str,
        info: dict,
        files: dict,
        cert_fingerprint: Optional[str],
    ) -> Optional[set[str]]:
        sender = Device(
            alias=info.get("alias", "Ismeretlen eszköz"),
            ip=ip,
            port=int(info.get("port", self.settings.port)),
            protocol=info.get("protocol", PROTOCOL_HTTPS),
            fingerprint=info.get("fingerprint") or ip,
            version=info.get("version", "2.1"),
            device_model=info.get("deviceModel"),
            device_type=DeviceType.from_wire(info.get("deviceType")),
        )
        file_items = {fid: FileItem.from_dto(fid, dto) for fid, dto in files.items()}
        session = TransferSession(
            session_id=session_id,
            direction=SessionDirection.RECEIVE,
            device=sender,
            files=file_items,
            status=SessionStatus.WAITING_FOR_ACCEPT,
        )
        with self._lock:
            self.sessions[session_id] = session

        if self.settings.quick_save:
            for item in file_items.values():
                item.status = FileTransferStatus.IN_PROGRESS
            session.status = SessionStatus.IN_PROGRESS
            GLib.idle_add(self._emit_quick_save_started, session)
            return set(file_items.keys())

        event = threading.Event()
        holder: dict = {}
        with self._lock:
            self._decision_events[session_id] = (event, holder)
        GLib.idle_add(self._emit_incoming_request, session)

        answered = event.wait(_INCOMING_DECISION_TIMEOUT)
        with self._lock:
            self._decision_events.pop(session_id, None)

        if not answered or not holder.get("accept"):
            with self._lock:
                self.sessions.pop(session_id, None)
            session.status = SessionStatus.DECLINED
            for item in file_items.values():
                item.status = FileTransferStatus.DECLINED
            GLib.idle_add(self._emit_finished, session)
            return None

        for item in file_items.values():
            item.status = FileTransferStatus.IN_PROGRESS
        session.status = SessionStatus.IN_PROGRESS
        return set(file_items.keys())

    def respond_incoming(self, session_id: str, accept: bool) -> None:
        with self._lock:
            entry = self._decision_events.get(session_id)
        if entry:
            event, holder = entry
            holder["accept"] = accept
            event.set()

    def on_file_upload_start(self, session_id: str, file_id: str, file_dto: dict) -> Optional[str]:
        with self._lock:
            session = self.sessions.get(session_id)
            if not session:
                return None
            item = session.files.get(file_id)
            if not item:
                return None
            path = self._reserve_save_path(item.file_name)
            item.save_path = str(path)
            return str(path)

    def _reserve_save_path(self, file_name: str) -> Path:
        safe_name = os.path.basename(file_name).strip().replace("\\", "_") or "file"
        base_dir = Path(self.settings.save_directory)
        base_dir.mkdir(parents=True, exist_ok=True)
        stem, suffix = os.path.splitext(safe_name)
        candidate = base_dir / safe_name
        counter = 1
        while candidate.exists() or candidate in self._reserved_paths:
            candidate = base_dir / f"{stem} ({counter}){suffix}"
            counter += 1
        self._reserved_paths.add(candidate)
        return candidate

    def on_file_upload_progress(self, session_id: str, file_id: str, received: int, total: int) -> None:
        with self._lock:
            session = self.sessions.get(session_id)
            if session and file_id in session.files:
                session.files[file_id].bytes_sent = received

    def on_file_upload_end(self, session_id: str, file_id: str, success: bool) -> None:
        with self._lock:
            session = self.sessions.get(session_id)
            if not session or file_id not in session.files:
                return
            item = session.files[file_id]
            item.status = FileTransferStatus.FINISHED if success else FileTransferStatus.FAILED
            if success:
                item.bytes_sent = item.size
            if item.save_path:
                self._reserved_paths.discard(Path(item.save_path))

    def on_session_end(self, session_id: str, reason: str) -> None:
        with self._lock:
            session = self.sessions.pop(session_id, None)
        if not session:
            return
        any_failed = any(f.status == FileTransferStatus.FAILED for f in session.files.values())
        if reason == "cancelled":
            session.status = SessionStatus.CANCELLED
        elif any_failed:
            session.status = SessionStatus.FINISHED_WITH_ERRORS
        else:
            session.status = SessionStatus.FINISHED

        for item in session.files.values():
            if item.status == FileTransferStatus.FINISHED and item.save_path:
                self.history.add(
                    HistoryEntry(
                        file_name=item.file_name,
                        file_type=item.file_type,
                        size=item.size,
                        save_path=item.save_path,
                        sender_alias=session.device.alias,
                        received_at=time.time(),
                        is_text=item.is_text,
                        text_preview=item.preview if item.is_text else None,
                    )
                )
        GLib.idle_add(self._emit_finished, session)

    def on_cancel_received(self, ip: str, session_id: str) -> None:
        with self._lock:
            send_session = self._outgoing_by_remote_session.get(session_id)
        if send_session and send_session.device.ip == ip:
            send_session.cancel_event.set()

    def _emit_incoming_request(self, session: TransferSession) -> bool:
        self.emit("incoming-request", session)
        return False

    def _emit_quick_save_started(self, session: TransferSession) -> bool:
        self.emit("session-progress", session)
        self.emit("toast", f"{session.device.alias} — gyors mentés folyamatban")
        return False

    def _emit_finished(self, session: TransferSession) -> bool:
        self.emit("session-finished", session)
        return False

    # -- outgoing sends ------------------------------------------------

    def send_files(self, device: Device, items: list[FileItem]) -> TransferSession:
        session = TransferSession(
            session_id=f"pending-{uuid.uuid4()}",
            direction=SessionDirection.SEND,
            device=device,
            files={i.id: i for i in items},
            status=SessionStatus.WAITING_FOR_ACCEPT,
        )
        with self._lock:
            self.sessions[session.session_id] = session
        threading.Thread(
            target=self._send_worker, args=(session,), daemon=True, name="localsend-send"
        ).start()
        return session

    def send_text(self, device: Device, text: str) -> TransferSession:
        data = text.encode("utf-8")
        item = FileItem(
            id=str(uuid.uuid4()),
            file_name="message.txt",
            size=len(data),
            file_type=TEXT_MIME_TYPE,
            data=data,
            preview=text,
        )
        return self.send_files(device, [item])

    def _send_worker(self, session: TransferSession, pin: Optional[str] = None) -> None:
        info_dto = self.identity.to_register_dto()
        files_dto = {i.id: i.to_dto() for i in session.files.values()}
        result = http_client.prepare_upload(session.device, info_dto, files_dto, pin=pin)

        if result.status == 401:
            self._request_pin_and_retry(session)
            return
        if result.status == 409:
            self._fail_send(session, "A célgép jelenleg foglalt (másik átvitel folyamatban van)")
            return
        if result.status in (403, 204):
            for item in session.files.values():
                item.status = FileTransferStatus.DECLINED
            session.status = SessionStatus.DECLINED
            self._finish_send(session)
            return
        if result.status != 200 or not result.session_id:
            self._fail_send(session, result.message or "Nem sikerült kapcsolódni az eszközhöz")
            return

        real_session_id = result.session_id
        with self._lock:
            self.sessions.pop(session.session_id, None)
            session.session_id = real_session_id
            self.sessions[real_session_id] = session
            self._outgoing_by_remote_session[real_session_id] = session

        session.status = SessionStatus.IN_PROGRESS
        tokens = result.tokens or {}
        for fid, item in session.files.items():
            if fid not in tokens:
                item.status = FileTransferStatus.SKIPPED

        for fid, token in tokens.items():
            if session.cancel_event.is_set():
                break
            item = session.files[fid]

            def progress(sent: int, total: int, item=item) -> None:
                item.bytes_sent = sent

            try:
                if item.data is not None:
                    ok = http_client.upload_file(
                        session.device, real_session_id, fid, token, item.size,
                        data=item.data, progress_cb=progress, cancel_event=session.cancel_event,
                    )
                else:
                    ok = http_client.upload_file(
                        session.device, real_session_id, fid, token, item.size,
                        file_path=item.path, progress_cb=progress, cancel_event=session.cancel_event,
                    )
            except Exception:
                log.exception("upload_file crashed for %s", item.file_name)
                ok = False

            if session.cancel_event.is_set() and not ok:
                item.status = FileTransferStatus.CANCELLED
            else:
                item.status = FileTransferStatus.FINISHED if ok else FileTransferStatus.FAILED

        with self._lock:
            self._outgoing_by_remote_session.pop(real_session_id, None)

        if session.cancel_event.is_set():
            http_client.cancel(session.device, real_session_id)
            session.status = SessionStatus.CANCELLED
        else:
            any_failed = any(f.status == FileTransferStatus.FAILED for f in session.files.values())
            session.status = SessionStatus.FINISHED_WITH_ERRORS if any_failed else SessionStatus.FINISHED
        self._finish_send(session)

    def _request_pin_and_retry(self, session: TransferSession) -> None:
        event = threading.Event()
        holder: dict = {}
        with self._lock:
            self._decision_events[session.session_id] = (event, holder)
        GLib.idle_add(self.emit, "pin-required", session)
        answered = event.wait(_PIN_PROMPT_TIMEOUT)
        with self._lock:
            self._decision_events.pop(session.session_id, None)
        if answered and holder.get("pin"):
            self._send_worker(session, pin=holder["pin"])
        else:
            self._fail_send(session, "PIN szükséges")

    def answer_pin_request(self, session_id: str, pin: str) -> None:
        with self._lock:
            entry = self._decision_events.get(session_id)
        if entry:
            event, holder = entry
            holder["pin"] = pin
            event.set()

    def _fail_send(self, session: TransferSession, message: str) -> None:
        session.status = SessionStatus.FAILED
        for item in session.files.values():
            if item.status in (FileTransferStatus.QUEUED, FileTransferStatus.WAITING):
                item.status = FileTransferStatus.FAILED
                item.error = message
        self._finish_send(session)

    def _finish_send(self, session: TransferSession) -> None:
        with self._lock:
            self.sessions.pop(session.session_id, None)
        GLib.idle_add(self._emit_finished, session)

    def cancel_session(self, session_id: str) -> None:
        with self._lock:
            session = self.sessions.get(session_id)
        if session:
            session.cancel_event.set()

    def _tick(self) -> bool:
        with self._lock:
            active = [s for s in self.sessions.values() if s.status == SessionStatus.IN_PROGRESS]
        for session in active:
            self.emit("session-progress", session)
        return True
