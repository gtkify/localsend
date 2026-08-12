"""Plain data models used across the discovery, protocol and UI layers."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class DeviceType(str, Enum):
    MOBILE = "mobile"
    DESKTOP = "desktop"
    WEB = "web"
    HEADLESS = "headless"
    SERVER = "server"

    @classmethod
    def from_wire(cls, value: Optional[str]) -> "DeviceType":
        try:
            return cls(value.lower()) if value else cls.DESKTOP
        except ValueError:
            return cls.DESKTOP


@dataclass
class Device:
    """A device discovered on the network (or ourselves)."""

    alias: str
    ip: str
    port: int
    protocol: str  # "http" | "https"
    fingerprint: str
    version: str = "2.1"
    device_model: Optional[str] = None
    device_type: DeviceType = DeviceType.DESKTOP
    download_api: bool = False
    last_seen: float = field(default_factory=time.time)

    @property
    def key(self) -> str:
        """Stable identity for a device: its certificate/HTTP fingerprint."""
        return self.fingerprint

    @property
    def base_url(self) -> str:
        return f"{self.protocol}://{self.ip}:{self.port}"

    def touch(self) -> None:
        self.last_seen = time.time()


class FileTransferStatus(str, Enum):
    QUEUED = "queued"
    WAITING = "waiting"  # waiting for recipient's accept/decline
    IN_PROGRESS = "in_progress"
    FINISHED = "finished"
    FAILED = "failed"
    SKIPPED = "skipped"
    DECLINED = "declined"
    CANCELLED = "cancelled"


@dataclass
class FileItem:
    """A single file offered/transferred in a session."""

    id: str
    file_name: str
    size: int
    file_type: str
    path: Optional[str] = None  # local path, set for outgoing files
    data: Optional[bytes] = field(default=None, repr=False)  # in-memory payload (e.g. text messages)
    preview: Optional[str] = None  # used for text messages
    sha256: Optional[str] = None
    status: FileTransferStatus = FileTransferStatus.QUEUED
    bytes_sent: int = 0
    token: Optional[str] = None  # assigned by receiver on accept
    save_path: Optional[str] = None  # local destination, set for incoming files
    error: Optional[str] = None

    def to_dto(self) -> dict:
        dto = {
            "id": self.id,
            "fileName": self.file_name,
            "size": self.size,
            "fileType": self.file_type,
        }
        if self.sha256:
            dto["sha256"] = self.sha256
        if self.preview is not None:
            dto["preview"] = self.preview
        return dto

    @classmethod
    def from_dto(cls, file_id: str, dto: dict) -> "FileItem":
        return cls(
            id=file_id,
            file_name=dto.get("fileName", file_id),
            size=int(dto.get("size", 0)),
            file_type=dto.get("fileType", "application/octet-stream"),
            preview=dto.get("preview"),
            sha256=dto.get("sha256"),
        )

    @property
    def is_text(self) -> bool:
        return self.file_type.startswith("text/")


class SessionDirection(str, Enum):
    SEND = "send"
    RECEIVE = "receive"


class SessionStatus(str, Enum):
    WAITING_FOR_ACCEPT = "waiting_for_accept"
    IN_PROGRESS = "in_progress"
    FINISHED = "finished"
    FINISHED_WITH_ERRORS = "finished_with_errors"
    DECLINED = "declined"
    CANCELLED = "cancelled"
    FAILED = "failed"


@dataclass
class TransferSession:
    """One send or receive operation, possibly containing many files."""

    session_id: str
    direction: SessionDirection
    device: Device
    files: dict[str, FileItem]
    status: SessionStatus = SessionStatus.WAITING_FOR_ACCEPT
    created_at: float = field(default_factory=time.time)
    cancel_event: threading.Event = field(default_factory=threading.Event, repr=False)

    @property
    def total_size(self) -> int:
        return sum(f.size for f in self.files.values())

    @property
    def bytes_transferred(self) -> int:
        return sum(f.bytes_sent for f in self.files.values())

    @property
    def is_done(self) -> bool:
        return all(
            f.status
            in (
                FileTransferStatus.FINISHED,
                FileTransferStatus.FAILED,
                FileTransferStatus.SKIPPED,
                FileTransferStatus.DECLINED,
                FileTransferStatus.CANCELLED,
            )
            for f in self.files.values()
        )
