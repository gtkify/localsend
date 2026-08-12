"""UDP multicast discovery, matching the LocalSend protocol v2.1.

Devices announce themselves on 224.0.0.167:53317 (by default) with a JSON
`MulticastMessageV2` datagram. Peers that see an announcement reply directly
(unicast) with their own, non-announcing info so both sides learn about each
other from a single broadcast.
"""
from __future__ import annotations

import json
import logging
import socket
import struct
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

from ..constants import ANNOUNCE_INTERVAL_SECONDS, PROTOCOL_VERSION

log = logging.getLogger(__name__)


@dataclass
class SelfInfo:
    alias: str
    device_model: Optional[str]
    device_type: str
    fingerprint: str
    port: int
    protocol: str
    download: bool = False

    def to_message(self, announce: bool) -> dict:
        return {
            "alias": self.alias,
            "version": PROTOCOL_VERSION,
            "deviceModel": self.device_model,
            "deviceType": self.device_type,
            "fingerprint": self.fingerprint,
            "port": self.port,
            "protocol": self.protocol,
            "download": self.download,
            "announce": announce,
        }


# (ip, message_dict) -> None, always called from the discovery thread.
OnMessage = Callable[[str, dict], None]


class Discovery:
    def __init__(self, group: str, port: int, self_info_provider: Callable[[], SelfInfo]):
        self._group = group
        self._port = port
        self._self_info_provider = self_info_provider
        self._sock: Optional[socket.socket] = None
        self._running = False
        self._listen_thread: Optional[threading.Thread] = None
        self._announce_thread: Optional[threading.Thread] = None
        self._on_message: Optional[OnMessage] = None
        self._wake = threading.Event()

    def set_on_message(self, callback: OnMessage) -> None:
        self._on_message = callback

    def start(self) -> None:
        if self._running:
            return
        self._sock = self._create_socket()
        self._running = True
        self._listen_thread = threading.Thread(
            target=self._listen_loop, name="localsend-discovery-listen", daemon=True
        )
        self._announce_thread = threading.Thread(
            target=self._announce_loop, name="localsend-discovery-announce", daemon=True
        )
        self._listen_thread.start()
        self._announce_thread.start()

    def stop(self) -> None:
        self._running = False
        self._wake.set()
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass

    def announce_now(self) -> None:
        """Send an immediate announcement (used by the manual refresh button)."""
        self._wake.set()

    def _create_socket(self) -> socket.socket:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            except OSError:
                pass
        sock.bind(("", self._port))

        mreq = struct.pack("4s4s", socket.inet_aton(self._group), socket.inet_aton("0.0.0.0"))
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, 0)
        return sock

    def _send(self, payload: dict, address: tuple[str, int]) -> None:
        if not self._sock:
            return
        try:
            self._sock.sendto(json.dumps(payload).encode("utf-8"), address)
        except OSError as exc:
            log.debug("Failed to send discovery packet to %s: %s", address, exc)

    def _announce_loop(self) -> None:
        # Send one immediately, then periodically.
        while self._running:
            info = self._self_info_provider()
            self._send(info.to_message(announce=True), (self._group, self._port))
            self._wake.wait(ANNOUNCE_INTERVAL_SECONDS)
            self._wake.clear()

    def _listen_loop(self) -> None:
        assert self._sock is not None
        my_fingerprint_getter = lambda: self._self_info_provider().fingerprint
        while self._running:
            try:
                data, addr = self._sock.recvfrom(65535)
            except OSError:
                break
            try:
                message = json.loads(data.decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue

            fingerprint = message.get("fingerprint")
            if not fingerprint or fingerprint == my_fingerprint_getter():
                continue

            ip = addr[0]
            if self._on_message:
                try:
                    self._on_message(ip, message)
                except Exception:
                    log.exception("on_message callback failed")

            if message.get("announce"):
                info = self._self_info_provider()
                reply_port = message.get("port", self._port)
                self._send(info.to_message(announce=False), (ip, reply_port))
