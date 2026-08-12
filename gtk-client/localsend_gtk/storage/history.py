"""Log of received files, persisted as JSON so it survives restarts."""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

from .paths import data_dir

_MAX_ENTRIES = 500


@dataclass
class HistoryEntry:
    file_name: str
    file_type: str
    size: int
    save_path: str
    sender_alias: str
    received_at: float
    is_text: bool = False
    text_preview: Optional[str] = None


class History:
    def __init__(self) -> None:
        self._path = data_dir() / "history.json"
        self._entries: list[HistoryEntry] = self._load()

    def _load(self) -> list[HistoryEntry]:
        if not self._path.exists():
            return []
        try:
            raw = json.loads(self._path.read_text())
            return [HistoryEntry(**item) for item in raw]
        except (json.JSONDecodeError, OSError, TypeError):
            return []

    def _save(self) -> None:
        data = [asdict(e) for e in self._entries]
        self._path.write_text(json.dumps(data, indent=2, ensure_ascii=False))

    def add(self, entry: HistoryEntry) -> None:
        self._entries.insert(0, entry)
        del self._entries[_MAX_ENTRIES:]
        self._save()

    def all(self) -> list[HistoryEntry]:
        return list(self._entries)

    def clear(self) -> None:
        self._entries.clear()
        self._save()


def now() -> float:
    return time.time()
