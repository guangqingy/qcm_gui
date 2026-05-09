# -*- coding: utf-8 -*-
"""Small persisted app memory for the QCM200 monitor."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
from typing import Any

from qcm_buffer import DEFAULT_MAX_BUFFER_POINTS
from qcm_instrument import DEFAULT_BAUD_RATE, DEFAULT_GATE_TIME


APP_DIR = Path.home() / ".qcm200_monitor"
MEMORY_FILE = APP_DIR / "memory.json"
DEFAULT_SAVE_DIR = str(Path.home() / "Desktop")
MAX_RECENT_ITEMS = 8


@dataclass
class AppMemory:
    """User-facing preferences and recent activity remembered across launches."""

    last_port: str = ""
    baud_rate: int = DEFAULT_BAUD_RATE
    gate_time: float = DEFAULT_GATE_TIME
    save_dir: str = DEFAULT_SAVE_DIR
    snapshot_dir: str = DEFAULT_SAVE_DIR
    max_buffer_points: int = DEFAULT_MAX_BUFFER_POINTS
    recent_logs: list[str] = field(default_factory=list)
    recent_snapshots: list[str] = field(default_factory=list)
    last_device_id: str = ""

    @classmethod
    def load(cls, path: Path = MEMORY_FILE) -> "AppMemory":
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            return cls()
        if not isinstance(raw, dict):
            return cls()
        return cls.from_dict(raw)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "AppMemory":
        memory = cls()
        memory.last_port = str(raw.get("last_port") or "")
        memory.baud_rate = _positive_int(raw.get("baud_rate"), DEFAULT_BAUD_RATE)
        memory.gate_time = _positive_float(raw.get("gate_time"), DEFAULT_GATE_TIME)
        memory.save_dir = _valid_dir(raw.get("save_dir"), DEFAULT_SAVE_DIR)
        memory.snapshot_dir = _valid_dir(raw.get("snapshot_dir"), memory.save_dir)
        memory.max_buffer_points = _positive_int(raw.get("max_buffer_points"), DEFAULT_MAX_BUFFER_POINTS)
        memory.recent_logs = _recent_paths(raw.get("recent_logs"))
        memory.recent_snapshots = _recent_paths(raw.get("recent_snapshots"))
        memory.last_device_id = str(raw.get("last_device_id") or "")
        return memory

    def save(self, path: Path = MEMORY_FILE) -> None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        except OSError:
            # Persistence should never block acquisition or shutdown.
            pass

    def remember_connection(self, port: str, baud_rate: int, gate_time: float, device_id: str = "") -> None:
        self.last_port = port
        self.baud_rate = baud_rate
        self.gate_time = gate_time
        if device_id:
            self.last_device_id = device_id
        self.save()

    def remember_log(self, path: Path) -> None:
        self.save_dir = str(path.parent)
        self.recent_logs = _prepend_recent(str(path), self.recent_logs)
        self.save()

    def remember_snapshot(self, path: Path) -> None:
        self.snapshot_dir = str(path.parent)
        self.recent_snapshots = _prepend_recent(str(path), self.recent_snapshots)
        self.save()


def _positive_int(value: Any, fallback: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return fallback
    return parsed if parsed > 0 else fallback


def _positive_float(value: Any, fallback: float) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return fallback
    return parsed if parsed > 0 else fallback


def _valid_dir(value: Any, fallback: str) -> str:
    path = Path(str(value or fallback)).expanduser()
    if path.is_dir():
        return str(path)
    return fallback


def _recent_paths(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    recent: list[str] = []
    for item in value:
        text = str(item)
        if text and text not in recent:
            recent.append(text)
    return recent[:MAX_RECENT_ITEMS]


def _prepend_recent(path: str, recent: list[str]) -> list[str]:
    deduped = [item for item in recent if item != path]
    return [path, *deduped][:MAX_RECENT_ITEMS]
