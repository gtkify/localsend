"""Persistent application settings, stored as JSON under $XDG_CONFIG_HOME."""
from __future__ import annotations

import json
import platform
import random
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

from ..constants import (
    DEFAULT_MULTICAST_GROUP,
    DEFAULT_PORT,
    DEVICE_TYPE_DESKTOP,
    PROTOCOL_HTTPS,
)
from .paths import config_dir, default_receive_dir

_ADJECTIVES = [
    "Happy", "Clever", "Swift", "Bright", "Calm", "Bold", "Gentle", "Lucky",
    "Curious", "Nice", "Quiet", "Brave", "Sunny", "Cosmic", "Silent", "Witty",
]
_NOUNS = [
    "Fox", "Otter", "Falcon", "Panda", "Orange", "Comet", "Tiger", "Maple",
    "River", "Cloud", "Ember", "Willow", "Badger", "Lynx", "Aspen", "Coral",
]


def generate_alias() -> str:
    return f"{random.choice(_ADJECTIVES)} {random.choice(_NOUNS)}"


def _default_device_name() -> str:
    name = platform.node()
    return name.split(".")[0] if name else "Linux Device"


@dataclass
class Settings:
    alias: str = field(default_factory=generate_alias)
    device_model: str = field(default_factory=_default_device_name)
    device_type: str = DEVICE_TYPE_DESKTOP
    device_id: str = field(default_factory=lambda: str(uuid.uuid4()))

    port: int = DEFAULT_PORT
    multicast_group: str = DEFAULT_MULTICAST_GROUP
    protocol: str = PROTOCOL_HTTPS  # "http" | "https"

    save_directory: str = field(default_factory=lambda: str(default_receive_dir()))
    quick_save: bool = False  # auto-accept incoming transfers without asking

    pin: Optional[str] = None  # if set, senders must supply it

    theme: str = "system"  # "system" | "light" | "dark"

    favorite_fingerprints: list[str] = field(default_factory=list)

    minimize_to_background: bool = False  # close button hides to tray instead of quitting
    launch_at_startup: bool = False  # XDG autostart entry, launches hidden

    def save(self) -> None:
        path = self._path()
        path.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False))

    @staticmethod
    def _path() -> Path:
        return config_dir() / "config.json"

    @classmethod
    def load(cls) -> "Settings":
        path = cls._path()
        if not path.exists():
            settings = cls()
            settings.save()
            return settings
        try:
            data = json.loads(path.read_text())
        except (json.JSONDecodeError, OSError):
            return cls()
        known_fields = {f for f in cls.__dataclass_fields__}
        filtered = {k: v for k, v in data.items() if k in known_fields}
        return cls(**filtered)

    def is_favorite(self, fingerprint: str) -> bool:
        return fingerprint in self.favorite_fingerprints

    def toggle_favorite(self, fingerprint: str) -> bool:
        if fingerprint in self.favorite_fingerprints:
            self.favorite_fingerprints.remove(fingerprint)
            favored = False
        else:
            self.favorite_fingerprints.append(fingerprint)
            favored = True
        self.save()
        return favored
