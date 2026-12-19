"""Poller for one LabJack T7 over Modbus TCP (port of the Go gateway's labjack_poller.go).

Each channel is a 32-bit float (IEEE 754, big-endian) held in two registers. The connection is opened for each scan and
closed after it, as in the Go gateway, so a stale socket never builds up. Only reads are sent (function code 3).
"""

from __future__ import annotations

import logging
import math
import struct
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from gateway.config import LabJackConfig
from gateway.store import Store

log = logging.getLogger("gateway.labjack")
LABJACK_UNIT_ID = 0            # LabJack answers on unit id 0
REGISTERS_PER_FLOAT = 2


@dataclass(frozen=True)
class LabJackSummary:
    name: str
    ok: int
    errors: int
    seconds: float


def decode_float32(registers: list[int]) -> float:
    """Two 16-bit registers (high word first) to one float. Raises ValueError for NaN or infinity (broken sensor)."""
    if len(registers) != REGISTERS_PER_FLOAT:
        raise ValueError(f"expected {REGISTERS_PER_FLOAT} registers, got {len(registers)}")
    value = struct.unpack(">f", struct.pack(">HH", registers[0] & 0xFFFF, registers[1] & 0xFFFF))[0]
    if math.isnan(value) or math.isinf(value):
        raise ValueError(f"sensor value is {value} (broken thermocouple or open input)")
    return value


def make_tcp_client(cfg: LabJackConfig):
    """The real Modbus TCP client for one LabJack."""
    from pymodbus.client import ModbusTcpClient

    return ModbusTcpClient(host=cfg.host, port=cfg.port, timeout=cfg.timeout_ms / 1000.0, retries=0)


class LabJackPoller:
    """Reads every channel of one LabJack, every ``poll_interval_s``, until ``stop_event`` is set."""

    def __init__(self, cfg: LabJackConfig, store: Store, stop_event: threading.Event,
                 make_client: Callable = make_tcp_client, clock: Callable[[], float] = time.monotonic):
        self.cfg = cfg
        self.store = store
        self.stop_event = stop_event
        self.make_client = make_client
        self.clock = clock

    def scan_once(self) -> LabJackSummary:
        """Connect, read each channel once, disconnect. Never raises for a device or network problem."""
        started = self.clock()
        client = self.make_client(self.cfg)
        try:
            connected = bool(client.connect())
        except OSError as exc:
            connected, reason = False, str(exc)
        else:
            reason = "could not connect"
        if not connected:
            log.warning("labjack %s (%s:%d): connect failed: %s", self.cfg.name, self.cfg.host, self.cfg.port, reason)
            for channel in self.cfg.channels:
                self.store.set_error(channel.point, f"connect: {reason}")
            return LabJackSummary(self.cfg.name, 0, len(self.cfg.channels), self.clock() - started)

        ok = errors = 0
        try:
            for channel in self.cfg.channels:
                if self.stop_event.is_set():
                    break
                try:
                    response = client.read_holding_registers(channel.register, count=REGISTERS_PER_FLOAT,
                                                             device_id=LABJACK_UNIT_ID)
                    if response.isError():
                        raise ValueError(f"Modbus error reply: {response}")
                    temp = round(decode_float32(list(response.registers)), 1)
                except Exception as exc:  # noqa: BLE001  (any one bad channel must not stop the others)
                    self.store.set_error(channel.point, f"{type(exc).__name__}: {exc}")
                    errors += 1
                    continue
                self.store.set(channel.point, temp)
                ok += 1
        finally:
            client.close()
        return LabJackSummary(self.cfg.name, ok, errors, self.clock() - started)

    def run(self) -> None:
        log.info("labjack %s: polling %d channels at %s:%d every %g s", self.cfg.name, len(self.cfg.channels),
                 self.cfg.host, self.cfg.port, self.cfg.poll_interval_s)
        while not self.stop_event.is_set():
            cycle_start = self.clock()
            try:
                summary = self.scan_once()
                log.info("labjack %s: %d ok, %d errors, %.1f s", summary.name, summary.ok, summary.errors, summary.seconds)
            except Exception:  # noqa: BLE001
                log.exception("labjack %s: scan failed", self.cfg.name)
            remaining = self.cfg.poll_interval_s - (self.clock() - cycle_start)
            self.stop_event.wait(max(remaining, 0.0))
        log.info("labjack %s: stopped", self.cfg.name)
