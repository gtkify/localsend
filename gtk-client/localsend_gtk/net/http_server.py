"""HTTP(S) server implementing the LocalSend v2.1 REST API.

Endpoint reference (mirrors packages/core/src/http/server/v2.rs):

  POST /api/localsend/v2/register        -> RegisterResponseDtoV2
  GET  /api/localsend/v2/info             -> InfoResponseDtoV2
  POST /api/localsend/v2/prepare-upload   -> PrepareUploadResponseDtoV2 | 204 | 403 | 409
  POST /api/localsend/v2/upload           -> 200 | 403 | 500
  POST /api/localsend/v2/cancel           -> 200

Only one inbound upload session is accepted at a time (a second
prepare-upload while a session is active gets 409), matching the reference
implementation.

The handler calls back into a `ServerDelegate` (implemented by
transfer.manager.TransferManager) for every protocol event. Those calls run
on the request's worker thread (ThreadingHTTPServer spawns one thread per
connection) and may block -- e.g. `on_prepare_upload` blocks until the user
answers an accept/decline dialog on the GTK main thread.
"""
from __future__ import annotations

import json
import logging
import ssl
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional, Protocol
from urllib.parse import parse_qs, urlparse

from ..constants import API_PREFIX, PROTOCOL_VERSION

log = logging.getLogger(__name__)

_UPLOAD_CHUNK_SIZE = 256 * 1024
_MAX_PIN_ATTEMPTS = 3


class ServerDelegate(Protocol):
    def get_identity(self) -> dict: ...  # alias, deviceModel, deviceType, fingerprint, download

    def get_required_pin(self) -> Optional[str]: ...

    def on_register(self, ip: str, info: dict) -> None: ...

    def on_prepare_upload(
        self,
        session_id: str,
        ip: str,
        info: dict,
        files: dict,
        cert_fingerprint: Optional[str],
    ) -> Optional[set[str]]: ...

    def on_file_upload_start(self, session_id: str, file_id: str, file_dto: dict) -> Optional[str]: ...

    def on_file_upload_progress(self, session_id: str, file_id: str, received: int, total: int) -> None: ...

    def on_file_upload_end(self, session_id: str, file_id: str, success: bool) -> None: ...

    def on_session_end(self, session_id: str, reason: str) -> None: ...

    def on_cancel_received(self, ip: str, session_id: str) -> None: ...


class _SessionFile:
    __slots__ = ("dto", "token", "status")

    def __init__(self, dto: dict, token: str):
        self.dto = dto
        self.token = token
        self.status = "pending"  # pending -> in_progress -> finished|failed


class _ActiveSession:
    def __init__(self, session_id: str, sender_ip: str, files: dict[str, _SessionFile]):
        self.session_id = session_id
        self.sender_ip = sender_ip
        self.files = files

    def is_complete(self) -> bool:
        return all(f.status in ("finished", "failed") for f in self.files.values())


class LocalSendHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, delegate: ServerDelegate):
        super().__init__(address, _Handler)
        self.delegate = delegate
        self.session_lock = threading.Lock()
        self.active_session: Optional[_ActiveSession] = None
        self.session_pending = False  # slot claimed, session not yet created
        self.pin_attempts: dict[str, int] = {}


def create_server(host: str, port: int, delegate: ServerDelegate, ssl_context: Optional[ssl.SSLContext]) -> LocalSendHTTPServer:
    server = LocalSendHTTPServer((host, port), delegate)
    if ssl_context is not None:
        server.socket = ssl_context.wrap_socket(server.socket, server_side=True)
    return server


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: LocalSendHTTPServer

    def log_message(self, fmt: str, *args) -> None:
        log.debug("%s - %s", self.address_string(), fmt % args)

    # -- helpers ---------------------------------------------------------

    def _client_ip(self) -> str:
        return self.client_address[0]

    def _query(self) -> dict[str, str]:
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)
        return {k: v[0] for k, v in qs.items()}

    def _path(self) -> str:
        return urlparse(self.path).path

    def _read_json(self) -> Optional[dict]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return None
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None

    def _send_json(self, status: int, body: Optional[dict]) -> None:
        payload = b"" if body is None else json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        if payload:
            self.wfile.write(payload)

    def _send_empty(self, status: int) -> None:
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _cert_fingerprint(self) -> Optional[str]:
        # Python's ssl module only exposes a peer certificate when the
        # server explicitly requests + verifies one (CERT_OPTIONAL/REQUIRED
        # against a trusted CA). We run in CERT_NONE for self-signed peers,
        # so we never get one here -- the sender's *claimed* fingerprint in
        # the JSON payload is used instead, same as the reference server's
        # fallback for connections without a client certificate.
        return None

    def _check_pin(self) -> bool:
        required = self.server.delegate.get_required_pin()
        if not required:
            return True
        ip = self._client_ip()
        attempts = self.server.pin_attempts
        if attempts.get(ip, 0) >= _MAX_PIN_ATTEMPTS:
            self._send_json(429, {"message": "Too many requests"})
            return False
        pin = self._query().get("pin")
        if pin == required:
            attempts.pop(ip, None)
            return True
        attempts[ip] = attempts.get(ip, 0) + 1
        self._send_json(401, {"message": "Invalid PIN" if pin else "PIN required"})
        return False

    # -- routing -----------------------------------------------------------

    def do_GET(self) -> None:
        path = self._path()
        if path == f"{API_PREFIX}/info":
            self._handle_info()
        else:
            self._send_json(404, {"message": "Not found"})

    def do_POST(self) -> None:
        path = self._path()
        if path == f"{API_PREFIX}/register":
            self._handle_register()
        elif path == f"{API_PREFIX}/prepare-upload":
            self._handle_prepare_upload()
        elif path == f"{API_PREFIX}/upload":
            self._handle_upload()
        elif path == f"{API_PREFIX}/cancel":
            self._handle_cancel()
        else:
            self._send_json(404, {"message": "Not found"})

    # -- handlers ------------------------------------------------------

    def _handle_info(self) -> None:
        identity = self.server.delegate.get_identity()
        self._send_json(200, {**identity, "version": PROTOCOL_VERSION})

    def _handle_register(self) -> None:
        payload = self._read_json()
        if payload is not None:
            self.server.delegate.on_register(self._client_ip(), payload)
        identity = self.server.delegate.get_identity()
        self._send_json(200, {**identity, "version": PROTOCOL_VERSION})

    def _handle_prepare_upload(self) -> None:
        if not self._check_pin():
            return

        payload = self._read_json()
        if not payload or not payload.get("files"):
            self._send_json(400, {"message": "No files provided"})
            return

        server = self.server
        with server.session_lock:
            if server.active_session is not None or server.session_pending:
                self._send_json(409, {"message": "Blocked by another session"})
                return
            server.session_pending = True

        session_id = str(uuid.uuid4())
        try:
            decision = server.delegate.on_prepare_upload(
                session_id,
                self._client_ip(),
                payload.get("info", {}),
                payload["files"],
                self._cert_fingerprint(),
            )
        except Exception:
            log.exception("on_prepare_upload failed")
            decision = None
        finally:
            with server.session_lock:
                if server.active_session is None:
                    server.session_pending = False

        if decision is None:
            self._send_json(403, {"message": "Rejected"})
            return

        accepted_files = {
            fid: _SessionFile(dto, str(uuid.uuid4()))
            for fid, dto in payload["files"].items()
            if fid in decision
        }

        if not accepted_files:
            self._send_empty(204)
            return

        with server.session_lock:
            server.active_session = _ActiveSession(session_id, self._client_ip(), accepted_files)
            server.session_pending = False

        tokens = {fid: f.token for fid, f in accepted_files.items()}
        self._send_json(200, {"sessionId": session_id, "files": tokens})

    def _handle_upload(self) -> None:
        query = self._query()
        session_id = query.get("sessionId")
        file_id = query.get("fileId")
        token = query.get("token")
        if not (session_id and file_id and token):
            self._send_json(400, {"message": "Missing parameters"})
            return

        server = self.server
        with server.session_lock:
            session = server.active_session
            if (
                session is None
                or session.session_id != session_id
                or session.sender_ip != self._client_ip()
            ):
                self._send_json(403, {"message": "Invalid token or IP address"})
                return
            file = session.files.get(file_id)
            if file is None or file.token != token or file.status != "pending":
                self._send_json(403, {"message": "Invalid token or IP address"})
                return
            file.status = "in_progress"

        length = int(self.headers.get("Content-Length", "0") or "0")
        target_path = server.delegate.on_file_upload_start(session_id, file_id, file.dto)

        success = False
        if target_path is not None:
            success = self._stream_to_file(target_path, length, session_id, file_id)

        with server.session_lock:
            if server.active_session is session:
                file.status = "finished" if success else "failed"
                if session.is_complete():
                    server.active_session = None
        server.delegate.on_file_upload_end(session_id, file_id, success)
        if server.active_session is None:
            server.delegate.on_session_end(session_id, "finished")

        if success:
            self._send_empty(200)
        else:
            self._send_json(500, {"message": "Upload failed"})

    def _stream_to_file(self, path: str, length: int, session_id: str, file_id: str) -> bool:
        received = 0
        try:
            with open(path, "wb") as fh:
                remaining = length
                while remaining > 0:
                    chunk = self.rfile.read(min(_UPLOAD_CHUNK_SIZE, remaining))
                    if not chunk:
                        break
                    fh.write(chunk)
                    received += len(chunk)
                    remaining -= len(chunk)
                    self.server.delegate.on_file_upload_progress(session_id, file_id, received, length)
            return received == length
        except OSError:
            log.exception("Failed writing upload to %s", path)
            return False

    def _handle_cancel(self) -> None:
        session_id = self._query().get("sessionId")
        server = self.server
        if session_id:
            cancelled = False
            with server.session_lock:
                session = server.active_session
                if (
                    session is not None
                    and session.session_id == session_id
                    and session.sender_ip == self._client_ip()
                ):
                    server.active_session = None
                    cancelled = True
            if cancelled:
                server.delegate.on_session_end(session_id, "cancelled")
            else:
                server.delegate.on_cancel_received(self._client_ip(), session_id)
        self._send_empty(200)
