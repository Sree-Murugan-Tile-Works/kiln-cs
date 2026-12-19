"""Smoke test for the two ADAM-4561 USB to RS-485 converters and the kiln-room temperature meters behind them.

Question this answers: can the Raspberry Pi collect the room temperatures that the old PC and its Go gateway
(VelKilnMaster, gateway/poller.go) collected? It reads the same register of the same meters with the same serial
settings, in stages, so a failure shows which layer broke:

    detect  the converters show up as serial ports (and the configured port names exist)
    open    each port opens with the configured baud rate and parity
    one     one meter per bus answers a Modbus read
    full    every meter on the bus is read once, like one cycle of the old gateway

Usage (from the project root, with the project virtualenv active; settings are in tools/adam4561/config.yaml):

    python tools/adam4561/scan_test.py --stage detect
    python tools/adam4561/scan_test.py --stage one --bus east --slave 5
    python tools/adam4561/scan_test.py --stage all --east-port COM3 --west-port COM4     # on the Windows laptop
    python tools/adam4561/scan_test.py --stage full --bus west

``--stage all`` (the default) runs the four stages in order and stops at the first one that fails.
Exit code 0 means every stage that ran passed. It only reads: no Modbus write is ever sent.

Hardware: ``detect``, ``open``, ``one`` and ``full`` touch the real converters. Everything else (config, register
overrides, the open-thermocouple check, the stage logic) is pure logic and is covered by tests/tools/test_adam4561_scan_test.py
with a simulated Modbus device.
"""

from __future__ import annotations

import argparse
import copy
import os
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import yaml

DEFAULT_CONFIG = Path(__file__).with_name("config.yaml")
STAGE_ORDER = ("detect", "open", "one", "full")
BUS_NAMES = ("east", "west")
ADAM_HINTS = ("advantech", "adam")  # words that mark an ADAM converter in a port's description or manufacturer
FUNCTION_READ_HOLDING = 3
FUNCTION_READ_INPUT = 4


# --------------------------------------------------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class RegisterSpec:
    """Where one meter keeps its temperature."""
    address: int
    function_code: int
    scale: float


@dataclass
class Reading:
    """Result of reading one meter. ``error`` is set when no value could be read."""
    slave: int
    value_c: float | None = None
    error: str | None = None
    open_thermocouple: bool = False


@dataclass
class StageResult:
    """What one stage found: pass or fail, plus the lines to show the operator."""
    name: str
    ok: bool
    lines: list[str]


def load_config(path: Path | str = DEFAULT_CONFIG) -> dict:
    """Read the YAML settings and check the parts the script cannot work without."""
    with open(path, encoding="utf-8") as handle:
        cfg = yaml.safe_load(handle)
    for key in ("buses", "register", "polling", "max_valid_c"):
        if key not in cfg:
            raise ValueError(f"{path}: missing '{key}'")
    for name in BUS_NAMES:
        bus = cfg["buses"].get(name)
        if not bus:
            raise ValueError(f"{path}: missing bus '{name}'")
        for key in ("port", "baudrate", "parity", "data_bits", "stop_bits", "slaves"):
            if key not in bus:
                raise ValueError(f"{path}: bus '{name}' is missing '{key}'")
        if bus["parity"] not in ("N", "E", "O"):
            raise ValueError(f"{path}: bus '{name}' parity must be N, E or O, not {bus['parity']!r}")
    if cfg["register"]["function_code"] not in (FUNCTION_READ_HOLDING, FUNCTION_READ_INPUT):
        raise ValueError(f"{path}: register.function_code must be 3 or 4 (read-only functions)")
    return cfg


def apply_overrides(cfg: dict, east_port: str | None = None, west_port: str | None = None,
                    stagger_ms: int | None = None) -> dict:
    """Return a copy of ``cfg`` with command-line overrides applied (the input is not changed)."""
    result = copy.deepcopy(cfg)
    if east_port:
        result["buses"]["east"]["port"] = east_port
    if west_port:
        result["buses"]["west"]["port"] = west_port
    if stagger_ms is not None:
        for bus in result["buses"].values():
            bus["stagger_ms"] = stagger_ms
    return result


def register_for(cfg: dict, bus: dict, slave: int) -> RegisterSpec:
    """The register settings for one slave: the global block with that slave's override applied on top."""
    merged = dict(cfg["register"])
    merged.update((bus.get("slave_overrides") or {}).get(slave, {}))
    return RegisterSpec(address=merged["address"], function_code=merged["function_code"], scale=merged["scale"])


# --------------------------------------------------------------------------------------------------------------------
# Reading one meter
# --------------------------------------------------------------------------------------------------------------------

def read_meter(client, slave: int, spec: RegisterSpec, retries: int, max_valid_c: float) -> Reading:
    """Read one unsigned 16-bit temperature register, trying again after a failure.

    Never raises for a bus problem: a timeout, a wrong reply or a Modbus exception code comes back in
    ``Reading.error``. A value above ``max_valid_c`` is kept but flagged as an open thermocouple.
    """
    from pymodbus.exceptions import ModbusException  # imported here so the pure-logic parts load without pymodbus

    read = client.read_holding_registers if spec.function_code == FUNCTION_READ_HOLDING else client.read_input_registers
    last_error = "no attempt made"
    for _attempt in range(retries + 1):
        try:
            response = read(spec.address, count=1, device_id=slave)
        except (ModbusException, OSError) as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            continue
        if response.isError():
            last_error = f"Modbus error reply: {response}"
            continue
        if not getattr(response, "registers", None):
            last_error = "reply had no register data"
            continue
        value_c = response.registers[0] * spec.scale
        return Reading(slave=slave, value_c=value_c, open_thermocouple=value_c > max_valid_c)
    return Reading(slave=slave, error=last_error)


def format_reading(reading: Reading) -> str:
    """One line per meter for the report."""
    if reading.error:
        return f"  slave {reading.slave:>3}: NO REPLY  ({reading.error})"
    flag = "   <-- above limit, open thermocouple?" if reading.open_thermocouple else ""
    return f"  slave {reading.slave:>3}: {reading.value_c:8.1f} C{flag}"


# --------------------------------------------------------------------------------------------------------------------
# Real-hardware helpers (replaced by fakes in the tests)
# --------------------------------------------------------------------------------------------------------------------

def make_modbus_client(bus: dict, polling: dict):
    """A Modbus RTU client for one bus. ``retries=0``: this script does its own retrying, so each try is visible."""
    from pymodbus.client import ModbusSerialClient

    return ModbusSerialClient(
        port=bus["port"], baudrate=bus["baudrate"], bytesize=bus["data_bits"], parity=bus["parity"],
        stopbits=bus["stop_bits"], timeout=polling["timeout_ms"] / 1000.0, retries=0,
    )


def open_serial_port(bus: dict, timeout_s: float = 1.0):
    """Open the raw serial port (no Modbus) to prove the OS lets us use it."""
    import serial

    return serial.Serial(port=bus["port"], baudrate=bus["baudrate"], bytesize=bus["data_bits"],
                         parity=bus["parity"], stopbits=bus["stop_bits"], timeout=timeout_s)


def list_serial_ports():
    """Every serial port the OS knows, as pyserial ``ListPortInfo`` objects."""
    from serial.tools import list_ports

    return list(list_ports.comports())


def _selected_buses(cfg: dict, bus_choice: str) -> list[tuple[str, dict]]:
    names = BUS_NAMES if bus_choice == "both" else (bus_choice,)
    return [(name, cfg["buses"][name]) for name in names]


# --------------------------------------------------------------------------------------------------------------------
# Stages
# --------------------------------------------------------------------------------------------------------------------

def stage_detect(cfg: dict, bus_choice: str, list_ports: Callable = list_serial_ports,
                 path_exists: Callable[[str], bool] = os.path.exists) -> StageResult:
    """Stage 1: list the serial ports and check each configured port name exists."""
    ports = list_ports()
    lines = [f"Serial ports the OS reports: {len(ports)}"]
    adam_count = 0
    for info in ports:
        text = f"{info.description} {info.manufacturer or ''} {info.product or ''}".lower()
        is_adam = any(hint in text for hint in ADAM_HINTS)
        adam_count += is_adam
        vid_pid = f"{info.vid:04x}:{info.pid:04x}" if info.vid is not None else "----:----"
        lines.append(f"  {info.device:<18} USB {vid_pid}  {info.description}{'   <-- ADAM / Advantech' if is_adam else ''}")
    lines.append(f"Ports that look like ADAM converters: {adam_count} (expected 2 with both converters plugged in)")

    known = {info.device for info in ports}
    ok = True
    for name, bus in _selected_buses(cfg, bus_choice):
        found = bus["port"] in known or path_exists(bus["port"])
        ok &= found
        lines.append(f"  configured {name} port {bus['port']}: {'found' if found else 'NOT FOUND'}")
    if not ok:
        lines.append("Fix: check 'lsusb' and 'dmesg' for the converters, then the udev rule (project/adam4561-pi-test-plan.md).")
    return StageResult("detect", ok, lines)


def stage_open(cfg: dict, bus_choice: str, open_port: Callable = open_serial_port) -> StageResult:
    """Stage 2: open each configured port with its serial settings, then close it."""
    lines, ok = [], True
    for name, bus in _selected_buses(cfg, bus_choice):
        settings = f"{bus['baudrate']} {bus['data_bits']}{bus['parity']}{bus['stop_bits']}"
        try:
            handle = open_port(bus)
            handle.close()
            lines.append(f"  {name}: opened {bus['port']} at {settings}")
        except OSError as exc:  # pyserial's SerialException is an OSError
            ok = False
            lines.append(f"  {name}: CANNOT OPEN {bus['port']} at {settings}: {exc}")
    if not ok:
        lines.append("Fix on the Pi: add the user to the 'dialout' group (sudo usermod -aG dialout $USER, then log in again).")
    return StageResult("open", ok, lines)


def stage_one(cfg: dict, bus_choice: str, slave: int | None, make_client: Callable = make_modbus_client) -> StageResult:
    """Stage 3: read a single meter per bus (``slave``, or the first slave in the config)."""
    lines, ok = [], True
    for name, bus in _selected_buses(cfg, bus_choice):
        target = slave if slave is not None else bus["slaves"][0]
        client = make_client(bus, cfg["polling"])
        if not client.connect():
            ok = False
            lines.append(f"  {name}: could not connect the Modbus client to {bus['port']}")
            continue
        try:
            reading = read_meter(client, target, register_for(cfg, bus, target), cfg["polling"]["retries"], cfg["max_valid_c"])
        finally:
            client.close()
        ok &= reading.error is None
        lines.append(f"  {name} ({bus['port']}):")
        lines.append(format_reading(reading))
    if not ok:
        lines.append("Fix: check A/B wiring and polarity, the slave address, 9600 8E1 on the meter, and the converter's DIP switches.")
    return StageResult("one", ok, lines)


def stage_full(cfg: dict, bus_choice: str, make_client: Callable = make_modbus_client,
               sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic) -> StageResult:
    """Stage 4: read every meter on the bus once with the configured pause between meters (one old-gateway cycle)."""
    lines, any_ok = [], False
    for name, bus in _selected_buses(cfg, bus_choice):
        client = make_client(bus, cfg["polling"])
        if not client.connect():
            lines.append(f"  {name}: could not connect the Modbus client to {bus['port']}")
            continue
        started = clock()
        readings = []
        try:
            for index, slave in enumerate(bus["slaves"]):
                if index and bus.get("stagger_ms"):
                    sleep(bus["stagger_ms"] / 1000.0)
                readings.append(read_meter(client, slave, register_for(cfg, bus, slave),
                                           cfg["polling"]["retries"], cfg["max_valid_c"]))
        finally:
            client.close()
        replied = [r for r in readings if r.error is None]
        failed = [r for r in readings if r.error is not None]
        open_tc = [r for r in replied if r.open_thermocouple]
        any_ok |= bool(replied)
        lines.append(f"  {name} ({bus['port']}): {len(replied)} replied, {len(failed)} no reply, "
                     f"{len(open_tc)} above {cfg['max_valid_c']} C, scan took {clock() - started:.1f} s")
        lines.extend(format_reading(r) for r in readings)
    return StageResult("full", any_ok, lines)


# --------------------------------------------------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------------------------------------------------

def run_stages(stages: list[str], cfg: dict, bus_choice: str, slave: int | None, print_line: Callable[[str], None],
               **hooks) -> bool:
    """Run the named stages in order, printing each result; stop at the first failure. ``hooks`` replace hardware calls."""
    runners = {
        "detect": lambda: stage_detect(cfg, bus_choice, **{k: v for k, v in hooks.items() if k in ("list_ports", "path_exists")}),
        "open": lambda: stage_open(cfg, bus_choice, **{k: v for k, v in hooks.items() if k == "open_port"}),
        "one": lambda: stage_one(cfg, bus_choice, slave, **{k: v for k, v in hooks.items() if k == "make_client"}),
        "full": lambda: stage_full(cfg, bus_choice, **{k: v for k, v in hooks.items() if k in ("make_client", "sleep", "clock")}),
    }
    for stage in stages:
        print_line(f"== stage: {stage}")
        result = runners[stage]()
        for line in result.lines:
            print_line(line)
        print_line(f"== {stage}: {'PASS' if result.ok else 'FAIL'}")
        if not result.ok:
            return False
    return True


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Smoke test for the ADAM-4561 converters and kiln temperature meters (read-only).")
    parser.add_argument("--stage", choices=("all", *STAGE_ORDER), default="all")
    parser.add_argument("--bus", choices=("east", "west", "both"), default="both")
    parser.add_argument("--slave", type=int, help="slave address for stage 'one' (default: first slave of each bus)")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--east-port", help="override the east port, e.g. COM3")
    parser.add_argument("--west-port", help="override the west port, e.g. COM4")
    parser.add_argument("--stagger-ms", type=int, help="override the pause between meters in stage 'full'")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    cfg = apply_overrides(load_config(args.config), args.east_port, args.west_port, args.stagger_ms)
    stages = list(STAGE_ORDER) if args.stage == "all" else [args.stage]
    return 0 if run_stages(stages, cfg, args.bus, args.slave, print) else 1


if __name__ == "__main__":
    sys.exit(main())
