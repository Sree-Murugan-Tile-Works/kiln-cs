"""Starts and stops the whole gateway: serial pollers, LabJack pollers, Modbus TCP server and pusher.

    python -m gateway --config gateway/config.yaml              run for real (on the Pi)
    python -m gateway --config gateway/config.yaml --simulate   same program with simulated meters (dev machine)
    python -m gateway --config gateway/config.yaml --once       read every point once, print a table, exit
    python -m gateway --config gateway/config.yaml --check      only check the settings

The gateway is logging only. A failure in any part is logged and contained; nothing here touches the fan control loop.
"""

from __future__ import annotations

import argparse
import dataclasses
import logging
import signal
import sys
import threading
from collections.abc import Callable
from pathlib import Path

from gateway.config import ConfigError, GatewayConfig, load_config
from gateway.labjack_poller import LabJackPoller, make_tcp_client
from gateway.pusher import Pusher
from gateway.serial_poller import SerialPoller, make_modbus_client
from gateway.sim import SimulatedLabJack, SimulatedMeterBus
from gateway.store import Store
from gateway.tcp_server import ModbusTcpServer

log = logging.getLogger("gateway")
DEFAULT_CONFIG = Path(__file__).with_name("config.yaml")
STATUS_INTERVAL_S = 60.0
SIM_STAGGER_MS = 20           # simulated buses answer at once, so there is no need for the real pause
SIM_INTERVAL_S = 5.0
LOG_LEVELS = {"debug": logging.DEBUG, "info": logging.INFO, "warn": logging.WARNING, "error": logging.ERROR}


def setup_logging(level: str, file: str = "") -> None:
    """Log to the console, or to ``file`` when one is given (same options as the Go gateway)."""
    handler = logging.FileHandler(file, encoding="utf-8") if file else logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(LOG_LEVELS[level])
    # pymodbus logs an ERROR for every meter that does not answer (dozens a minute when meters are not wired yet).
    # The pollers already log one summary per scan and the reason per point, so keep the library quiet unless debugging.
    logging.getLogger("pymodbus").setLevel(logging.DEBUG if level == "debug" else logging.CRITICAL)


def simulation_config(cfg: GatewayConfig) -> GatewayConfig:
    """The same settings with fast timing and the TCP server on a free port, for a simulated run."""
    buses = tuple(dataclasses.replace(bus, stagger_ms=SIM_STAGGER_MS) for bus in cfg.buses)
    polling = dataclasses.replace(cfg.polling, interval_s=min(cfg.polling.interval_s, SIM_INTERVAL_S))
    return dataclasses.replace(cfg, buses=buses, polling=polling)


class Gateway:
    """All the parts, built from one config. ``start()`` runs them on threads; ``stop()`` ends them."""

    def __init__(self, cfg: GatewayConfig, simulate: bool = False, stop_event: threading.Event | None = None,
                 store: Store | None = None):
        self.cfg = simulation_config(cfg) if simulate else cfg
        self.simulate = simulate
        self.stop_event = stop_event or threading.Event()
        self.store = store or Store()
        self.points = self.cfg.all_points()
        self.tcp: ModbusTcpServer | None = None
        self._threads: list[threading.Thread] = []

        serial_client = self._simulated_bus_client() if simulate else make_modbus_client
        labjack_client = self._simulated_labjack_client() if simulate else make_tcp_client
        self.serial_pollers = [SerialPoller(bus, self.cfg, self.store, self.stop_event, make_client=serial_client)
                               for bus in self.cfg.buses]
        self.labjack_pollers = [LabJackPoller(lj, self.store, self.stop_event, make_client=labjack_client)
                                for lj in self.cfg.labjacks if lj.enabled]
        self.pusher = Pusher(self.cfg.push, self.store, self.points, self.stop_event)

    # ---------------------------------------------------------------- simulated hardware

    def _simulated_bus_client(self) -> Callable:
        """Every other meter on each simulated bus answers, so a run shows both good and silent points."""
        buses = {bus.name: SimulatedMeterBus(present=set(bus.slaves[::2])) for bus in self.cfg.buses}
        return lambda bus, polling: buses[bus.name]

    def _simulated_labjack_client(self) -> Callable:
        devices = {lj.name: SimulatedLabJack({ch.register: 20.0 + i for i, ch in enumerate(lj.channels)})
                   for lj in self.cfg.labjacks}
        return lambda lj_cfg: devices[lj_cfg.name]

    # ---------------------------------------------------------------- run

    def start(self) -> None:
        for poller in self.serial_pollers:
            self._spawn(poller.run, f"bus-{poller.bus.name}")
        for poller in self.labjack_pollers:
            self._spawn(poller.run, f"labjack-{poller.cfg.name}")
        if self.cfg.push.url:
            self._spawn(self.pusher.run, "push")
        self._spawn(self._status_loop, "status")
        self._start_tcp_server()

    def _start_tcp_server(self) -> None:
        tcp = self.cfg.tcp
        if not tcp.enabled:
            log.info("Modbus TCP server: switched off")
            return
        try:
            self.tcp = ModbusTcpServer(tcp.host, 0 if self.simulate else tcp.port, self.store, self.points,
                                       self.cfg.register.scale, self.stop_event)
            self.tcp.start()
        except OSError as exc:       # port in use, or below 1024 without permission: keep logging without the server
            log.error("Modbus TCP server could not listen on %s:%d: %s", tcp.host, tcp.port, exc)
            self.tcp = None

    def _spawn(self, target: Callable[[], None], name: str) -> None:
        thread = threading.Thread(target=target, name=name, daemon=True)
        thread.start()
        self._threads.append(thread)

    def _status_loop(self) -> None:
        while not self.stop_event.wait(STATUS_INTERVAL_S):
            good, total = self.good_points()
            log.info("status: %d of %d points have a good reading", good, total)

    def good_points(self) -> tuple[int, int]:
        snapshot = self.store.snapshot()
        good = sum(1 for p in self.points if p in snapshot and snapshot[p].temp_c is not None)
        return good, len(self.points)

    def stop(self, timeout_s: float = 10.0) -> None:
        self.stop_event.set()
        if self.tcp:
            self.tcp.stop()
        for thread in self._threads:
            thread.join(timeout=timeout_s)
        still = [t.name for t in self._threads if t.is_alive()]
        if still:
            log.warning("threads still running after %g s: %s", timeout_s, still)

    def scan_all_once(self) -> None:
        """One read of every point (buses and LabJacks in parallel), for ``--once``."""
        workers = [threading.Thread(target=p.scan_once) for p in (*self.serial_pollers, *self.labjack_pollers)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        for poller in self.serial_pollers:
            poller.close()

    def table(self) -> list[str]:
        """One line per point: the value or the reason it has none."""
        snapshot = self.store.snapshot()
        lines = []
        for point in self.points:
            reading = snapshot.get(point)
            if reading is None:
                lines.append(f"  point {point:>3}: not read")
            elif reading.temp_c is None:
                lines.append(f"  point {point:>3}: NO VALUE  ({reading.error})")
            else:
                lines.append(f"  point {point:>3}: {reading.temp_c:8.1f} C")
        good, total = self.good_points()
        lines.append(f"{good} of {total} points have a good reading")
        return lines


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m gateway", description="Kiln room-temperature gateway (read-only).")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG), help="settings file (default: gateway/config.yaml)")
    parser.add_argument("--simulate", action="store_true", help="use simulated meters and LabJacks (no hardware)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="read every point once, print a table and exit")
    mode.add_argument("--check", action="store_true", help="only check the settings and exit")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        cfg = load_config(args.config)
    except ConfigError as exc:
        print(f"settings error: {exc}", file=sys.stderr)
        return 2
    setup_logging(cfg.logging.level, cfg.logging.file)
    if args.check:
        print(f"settings ok: {len(cfg.buses)} serial buses, {len(cfg.labjacks)} LabJacks, {len(cfg.all_points())} points")
        return 0

    gateway = Gateway(cfg, simulate=args.simulate)
    if args.once:
        gateway.scan_all_once()
        print("\n".join(gateway.table()))
        return 0 if gateway.good_points()[0] else 1

    def request_stop(signum, _frame):
        log.info("received signal %d, shutting down", signum)
        gateway.stop_event.set()

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    log.info("kiln gateway starting (%s): %d buses, %d LabJacks, %d points", "simulated" if args.simulate else "real",
             len(gateway.cfg.buses), len(gateway.labjack_pollers), len(gateway.points))
    gateway.start()
    gateway.stop_event.wait()
    gateway.stop()
    log.info("kiln gateway stopped")
    return 0
