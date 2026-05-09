# -*- coding: utf-8 -*-
"""In-memory acquisition buffers for the QCM200 monitor."""

from __future__ import annotations

from dataclasses import dataclass, field


DEFAULT_MAX_BUFFER_POINTS = 20000


@dataclass
class AcquisitionBuffer:
    """Bounded three-channel sample buffer used by the live chart."""

    max_points: int = DEFAULT_MAX_BUFFER_POINTS
    time_data: list[float] = field(default_factory=list)
    freq_data: list[float] = field(default_factory=list)
    res_data: list[float] = field(default_factory=list)

    def append(self, t: float, freq: float, res: float) -> None:
        self.time_data.append(t)
        self.freq_data.append(freq)
        self.res_data.append(res)
        self._trim()

    def clear(self) -> None:
        self.time_data.clear()
        self.freq_data.clear()
        self.res_data.clear()

    def snapshot(self) -> tuple[list[float], list[float], list[float]]:
        return list(self.time_data), list(self.freq_data), list(self.res_data)

    def __len__(self) -> int:
        return len(self.time_data)

    def _trim(self) -> None:
        if self.max_points <= 0:
            return
        overflow = len(self.time_data) - self.max_points
        if overflow <= 0:
            return
        del self.time_data[:overflow]
        del self.freq_data[:overflow]
        del self.res_data[:overflow]
