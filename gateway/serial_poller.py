"""Poller for one RS-485 bus of temperature meters (port of the Go gateway's poller.go).

Every ``polling.interval_s`` it reads each meter on the bus once, with the configured pause between meters, and puts the
results in the store. It only reads. A bus problem never raises out of here: the point gets an error in the store and
the loop carries on, so one dead converter cannot stop the other bus.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from gateway.config import GatewayConfig, SerialBus
from gateway.rtu import read_meter
from gateway.store import Store

log = logging.getLogger("gateway.serial")


@dataclass(frozen=True)
class ScanSummary:
    bus: str
    replied: int
    no_reply: int
    open_thermocouple: int
    seconds: float


def make_modbus_client(bus: SerialBus, polling):
    """The real Modbus RTU client for one bus. ``retries=0``: ``read_meter`` does its own retrying."""
    from pymodbus.client import ModbusSerialClient

    return ModbusSerialClient(
        port=bus.port, baudrate=bus.baudrate, bytesize=bus.data_bits, parity=bus.parity,
        stopbits=bus.stop_bits, timeout=polling.timeout_ms / 1000.0, retries=0,
    )


class SerialPoller:
    """Reads every meter on one bus, over and over, until ``stop_event`` is set."""

    def __init__(self, bus: SerialBus, cfg: GatewayConfig, store: Store, stop_event: threading.Event,
                 make_client: Callable = make_modbus_client, clock: Callable[[], float] = time.monotonic):
        self.bus = bus
        self.cfg = cfg
        self.store = store
        self.stop_event = stop_event
        self.make_client = make_client
        self.clock = clock
        self._client = None

    # ---------------------------------------------------------------- one scan

    def scan_once(self) -> ScanSummary:
        """Read every meter on the bus once. Reconnects first if the port is closed."""
        started = self.clock()
        if not self._ensure_connected():
            for slave in self.bus.slaves:
                self.store.set_error(slave, f"cannot open {self.bus.port}")
            return ScanSummary(self.bus.name, 0, len(self.bus.slaves), 0, self.clock() - started)

        replied = no_reply = open_tc = 0
        for index, slave in enumerate(self.bus.slaves):
            if index and self.bus.stagger_ms and self.stop_event.wait(self.bus.stagger_ms / 1000.0):
                break                                     # asked to stop during the pause
            if self.stop_event.is_set():
                break
            if not getattr(self._client, "connected", True):
                self._client.connect()                    # pymodbus closes the port after repeated misses
            reading = read_meter(self._client, slave, self.cfg.register_for(self.bus, slave),
                                 self.cfg.polling.retries, self.cfg.max_valid_c)
            if reading.error:
                self.store.set_error(slave, reading.error)
                no_reply += 1
            elif reading.open_thermocouple:
                self.store.set_error(slave, f"open thermocouple (meter reads {reading.value_c:g})")
                open_tc += 1
            else:
                self.store.set(slave, reading.value_c)
                replied += 1
        return ScanSummary(self.bus.name, replied, no_reply, open_tc, self.clock() - started)

    def _ensure_connected(self) -> bool:
        if self._client is None:
            self._client = self.make_client(self.bus, self.cfg.polling)
        if getattr(self._client, "connected", False):
            return True
        try:
            return bool(self._client.connect())
        except OSError as exc:
            log.warning("bus %s: cannot connect: %s", self.bus.name, exc)
            return False

    def close(self) -> None:
        if self._client is not None:
            try:
                self._client.close()
            except OSError:
                pass
            self._client = None

    # ---------------------------------------------------------------- the loop

    def run(self) -> None:
        """Scan, wait out the rest of the interval, repeat. Any unexpected error is logged and the loop continues."""
        log.info("bus %s: polling %d meters on %s every %g s", self.bus.name, len(self.bus.slaves),
                 self.bus.port, self.cfg.polling.interval_s)
        try:
            while not self.stop_event.is_set():
                cycle_start = self.clock()
                try:
                    summary = self.scan_once()
                    log.info("bus %s: %d replied, %d no reply, %d open thermocouple, %.1f s",
                             summary.bus, summary.replied, summary.no_reply, summary.open_thermocouple, summary.seconds)
                except Exception:  # noqa: BLE001  (keep polling whatever happens; the cause is logged)
                    log.exception("bus %s: scan failed", self.bus.name)
                    self.close()
                remaining = self.cfg.polling.interval_s - (self.clock() - cycle_start)
                self.stop_event.wait(max(remaining, 0.0))
        finally:
            self.close()
            log.info("bus %s: stopped", self.bus.name)
