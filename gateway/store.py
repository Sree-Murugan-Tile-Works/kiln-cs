"""Thread-safe store of the latest temperature for every point (port of the Go gateway's store.go).

The pollers write here, the Modbus TCP server and the pusher read. A point is a Modbus slave address (serial meters) or
a LabJack point number. A failed read keeps the time and the error text but has no value.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class PointReading:
    """Latest result for one point. ``temp_c`` is None when the last read failed (``error`` then says why)."""
    point: int
    temp_c: float | None
    read_time: float          # seconds since the epoch, from the store's clock
    error: str = ""


class Store:
    """Latest reading per point. All methods are safe to call from several threads."""

    def __init__(self, clock: Callable[[], float] = time.time):
        self._clock = clock
        self._lock = threading.RLock()
        self._readings: dict[int, PointReading] = {}

    def set(self, point: int, temp_c: float) -> None:
        """Record a successful reading."""
        with self._lock:
            self._readings[point] = PointReading(point, float(temp_c), self._clock())

    def set_error(self, point: int, message: str) -> None:
        """Record a failed read: the value is cleared so nobody mistakes an old one for current."""
        with self._lock:
            self._readings[point] = PointReading(point, None, self._clock(), message)

    def get(self, point: int) -> PointReading | None:
        with self._lock:
            return self._readings.get(point)

    def snapshot(self) -> dict[int, PointReading]:
        """A copy of every reading, so a caller can iterate without holding the lock."""
        with self._lock:
            return dict(self._readings)

    def register_value(self, point: int, scale: float = 1.0) -> int:
        """The unsigned 16-bit value for the Modbus TCP register map; 0 when there is no good reading.

        Same rule as the Go gateway: value / scale, truncated, and clamped to 0..65535 (a negative temperature or one
        too large for 16 bits must not wrap around).
        """
        reading = self.get(point)
        if reading is None or reading.temp_c is None:
            return 0
        if scale == 0:
            scale = 1.0
        return max(0, min(0xFFFF, int(reading.temp_c / scale)))
