"""Outgoing HTTP(S) calls to a remote LocalSend device (v2.1 protocol)."""
from __future__ import annotations

import http.client
import json
import logging
import ssl
import threading
from dataclasses import dataclass
from typing import Callable, Iterator, Optional
from urllib.parse import quote

from ..constants import API_PREFIX
from ..models import Device

log = logging.getLogger(__name__)

_CHUNK_SIZE = 256 * 1024
_TIMEOUT = 15

# A permissive client context: LocalSend peers use self-signed certificates,
# so we cannot validate against a CA. Trust-on-first-use by fingerprint
# pinning (comparing to the value announced over multicast) is the
# protocol's real defense here; full pinning is left as a roadmap item.
_INSECURE_CONTEXT = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
_INSECURE_CONTEXT.check_hostname = False
_INSECURE_CONTEXT.verify_mode = ssl.CERT_NONE


@dataclass
class PrepareUploadResult:
    status: int
    session_id: Optional[str] = None
    tokens: Optional[dict[str, str]] = None
    message: Optional[str] = None


def _connect(device: Device) -> http.client.HTTPConnection:
    if device.protocol == "https":
        return http.client.HTTPSConnection(
            device.ip, device.port, timeout=_TIMEOUT, context=_INSECURE_CONTEXT
        )
    return http.client.HTTPConnection(device.ip, device.port, timeout=_TIMEOUT)


def _pin_suffix(pin: Optional[str]) -> str:
    return f"pin={quote(pin)}" if pin else ""


def fetch_info(device: Device) -> Optional[dict]:
    try:
        conn = _connect(device)
        try:
            conn.request("GET", f"{API_PREFIX}/info")
            resp = conn.getresponse()
            data = resp.read()
        finally:
            conn.close()
        if resp.status == 200:
            return json.loads(data)
    except (OSError, http.client.HTTPException, json.JSONDecodeError) as exc:
        log.debug("fetch_info(%s) failed: %s", device.base_url, exc)
    return None


def register(device: Device, info_dto: dict) -> Optional[dict]:
    body = json.dumps(info_dto).encode("utf-8")
    try:
        conn = _connect(device)
        try:
            conn.request(
                "POST",
                f"{API_PREFIX}/register",
                body=body,
                headers={"Content-Type": "application/json", "Content-Length": str(len(body))},
            )
            resp = conn.getresponse()
            data = resp.read()
        finally:
            conn.close()
        if resp.status == 200:
            return json.loads(data)
    except (OSError, http.client.HTTPException, json.JSONDecodeError) as exc:
        log.debug("register(%s) failed: %s", device.base_url, exc)
    return None


def prepare_upload(
    device: Device, info_dto: dict, files_dto: dict[str, dict], pin: Optional[str] = None
) -> PrepareUploadResult:
    body = json.dumps({"info": info_dto, "files": files_dto}).encode("utf-8")
    path = f"{API_PREFIX}/prepare-upload"
    qs = _pin_suffix(pin)
    if qs:
        path = f"{path}?{qs}"
    try:
        conn = _connect(device)
        try:
            conn.request(
                "POST",
                path,
                body=body,
                headers={"Content-Type": "application/json", "Content-Length": str(len(body))},
            )
            resp = conn.getresponse()
            data = resp.read()
        finally:
            conn.close()
    except (OSError, http.client.HTTPException) as exc:
        log.debug("prepare_upload(%s) failed: %s", device.base_url, exc)
        return PrepareUploadResult(status=0, message=str(exc))

    if resp.status == 200:
        parsed = json.loads(data)
        return PrepareUploadResult(status=200, session_id=parsed["sessionId"], tokens=parsed["files"])
    if resp.status == 204:
        return PrepareUploadResult(status=204, tokens={})

    message = None
    try:
        message = json.loads(data).get("message")
    except (json.JSONDecodeError, AttributeError):
        pass
    return PrepareUploadResult(status=resp.status, message=message)


def _iter_file_chunks(path: str) -> Iterator[bytes]:
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(_CHUNK_SIZE)
            if not chunk:
                return
            yield chunk


def _iter_bytes_chunks(data: bytes) -> Iterator[bytes]:
    for start in range(0, len(data), _CHUNK_SIZE):
        yield data[start : start + _CHUNK_SIZE]


def upload_file(
    device: Device,
    session_id: str,
    file_id: str,
    token: str,
    size: int,
    *,
    file_path: Optional[str] = None,
    data: Optional[bytes] = None,
    pin: Optional[str] = None,
    progress_cb: Optional[Callable[[int, int], None]] = None,
    cancel_event: Optional[threading.Event] = None,
) -> bool:
    assert (file_path is None) != (data is None), "pass exactly one of file_path/data"

    query = f"sessionId={quote(session_id)}&fileId={quote(file_id)}&token={quote(token)}"
    pin_qs = _pin_suffix(pin)
    if pin_qs:
        query = f"{query}&{pin_qs}"

    chunks = _iter_file_chunks(file_path) if file_path is not None else _iter_bytes_chunks(data)

    try:
        conn = _connect(device)
        try:
            conn.putrequest("POST", f"{API_PREFIX}/upload?{query}")
            conn.putheader("Content-Type", "application/octet-stream")
            conn.putheader("Content-Length", str(size))
            conn.endheaders()

            sent = 0
            for chunk in chunks:
                if cancel_event is not None and cancel_event.is_set():
                    return False
                conn.send(chunk)
                sent += len(chunk)
                if progress_cb:
                    progress_cb(sent, size)

            resp = conn.getresponse()
            resp.read()
            return resp.status == 200
        finally:
            conn.close()
    except (OSError, http.client.HTTPException) as exc:
        log.debug("upload_file(%s, %s) failed: %s", device.base_url, file_id, exc)
        return False


def cancel(device: Device, session_id: str) -> None:
    try:
        conn = _connect(device)
        try:
            conn.request("POST", f"{API_PREFIX}/cancel?sessionId={quote(session_id)}")
            conn.getresponse().read()
        finally:
            conn.close()
    except (OSError, http.client.HTTPException) as exc:
        log.debug("cancel(%s, %s) failed: %s", device.base_url, session_id, exc)
