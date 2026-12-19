"""Simulated hardware for the gateway: same calls and the same errors as the real clients, so the whole gateway
runs and is tested on the dev machine (no serial port, no LabJack).

``SimulatedMeterBus`` imitates one RS-485 bus as seen through a pymodbus serial client. Which meters answer is a
parameter, and what they read comes from ``value_fn`` (the default is a stable made-up kiln profile).
"""

from __future__ import annotations

import math
from collections.abc import Callable

from pymodbus.exceptions import ModbusIOException

ValueFn = Callable[[int, int], "float | None"]


class SimResponse:
    """The part of a pymodbus reply the gateway uses."""

    def __init__(self, registers: list[int] | None = None, error: bool = False):
        self.registers = registers or []
        self._error = error

    def isError(self):  # noqa: N802  (pymodbus name)
        return self._error


def default_profile(slave: int, address: int) -> float:
    """A made-up but steady temperature per meter, so a simulated run has something to show."""
    return float(round(30 + 270 * math.exp(-slave / 8.0)))


class SimulatedMeterBus:
    """One simulated Modbus RTU bus. A slave not in ``present`` never answers (raises like a timeout)."""

    def __init__(self, present: set[int] | None = None, value_fn: ValueFn = default_profile,
                 connect_ok: bool = True):
        self.present = present            # None = every slave answers
        self.value_fn = value_fn
        self.connect_ok = connect_ok
        self.connected = False
        self.calls: list[tuple[int, int, int]] = []

    def connect(self) -> bool:
        self.connected = self.connect_ok
        return self.connect_ok

    def close(self) -> None:
        self.connected = False

    def _read(self, address: int, count: int = 1, device_id: int = 1) -> SimResponse:
        self.calls.append((device_id, address, count))
        if self.present is not None and device_id not in self.present:
            raise ModbusIOException("no response from slave")
        value = self.value_fn(device_id, address)
        if value is None:
            return SimResponse(error=True)
        return SimResponse([int(value) & 0xFFFF])

    read_holding_registers = _read
    read_input_registers = _read


class SimulatedLabJack:
    """One simulated LabJack on Modbus TCP. ``values`` maps a register to a float; a missing register is a Modbus error."""

    def __init__(self, values: dict[int, float] | None = None, connect_ok: bool = True):
        self.values = values or {}
        self.connect_ok = connect_ok
        self.connected = False
        self.calls: list[tuple[int, int, int]] = []

    def connect(self) -> bool:
        self.connected = self.connect_ok
        return self.connect_ok

    def close(self) -> None:
        self.connected = False

    def read_holding_registers(self, address: int, count: int = 1, device_id: int = 0) -> SimResponse:
        import struct

        self.calls.append((device_id, address, count))
        if address not in self.values or count != 2:
            return SimResponse(error=True)
        high, low = struct.unpack(">HH", struct.pack(">f", self.values[address]))
        return SimResponse([high, low])
