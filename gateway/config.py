"""Settings for the gateway: read from YAML, checked, and turned into plain dataclasses.

The YAML keys follow the old Go gateway's config.yaml (``serial``, ``register``, ``polling``, ``modbus_tcp``, ``push``,
``labjack``, ``logging``) so the old file can be read with little change. Nothing here touches hardware.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

FUNCTION_READ_HOLDING = 3
FUNCTION_READ_INPUT = 4
READ_ONLY_FUNCTIONS = (FUNCTION_READ_HOLDING, FUNCTION_READ_INPUT)
API_KEY_ENV = "KILN_GATEWAY_API_KEY"     # overrides push.api_key, so the key never has to sit in a tracked file
LOG_LEVELS = ("debug", "info", "warn", "error")


class ConfigError(ValueError):
    """The settings file is missing something or has a value the gateway cannot use."""


@dataclass(frozen=True)
class RegisterSpec:
    """Where one meter keeps its temperature."""
    address: int
    function_code: int
    scale: float


@dataclass(frozen=True)
class SerialBus:
    """One RS-485 bus (one ADAM-4561 converter) and the meters on it."""
    name: str
    port: str
    baudrate: int
    parity: str
    data_bits: int
    stop_bits: int
    slaves: tuple[int, ...]
    stagger_ms: int = 0
    slave_overrides: dict[int, dict] = field(default_factory=dict)


@dataclass(frozen=True)
class Polling:
    interval_s: float
    timeout_ms: int
    retries: int


@dataclass(frozen=True)
class LabJackChannel:
    point: int
    register: int


@dataclass(frozen=True)
class LabJackConfig:
    name: str
    host: str
    port: int
    channels: tuple[LabJackChannel, ...]
    poll_interval_s: float
    timeout_ms: int
    enabled: bool = True


@dataclass(frozen=True)
class TcpServerConfig:
    host: str
    port: int
    enabled: bool = True


@dataclass(frozen=True)
class PushConfig:
    url: str
    api_key: str
    interval_s: float
    timeout_s: float


@dataclass(frozen=True)
class LoggingConfig:
    level: str = "info"
    file: str = ""


@dataclass(frozen=True)
class GatewayConfig:
    buses: tuple[SerialBus, ...]
    register: RegisterSpec
    polling: Polling
    max_valid_c: float
    labjacks: tuple[LabJackConfig, ...]
    tcp: TcpServerConfig
    push: PushConfig
    logging: LoggingConfig

    def register_for(self, bus: SerialBus, slave: int) -> RegisterSpec:
        """The register settings for one slave: the global block with that slave's override applied on top."""
        merged = {"address": self.register.address, "function_code": self.register.function_code,
                  "scale": self.register.scale}
        merged.update(bus.slave_overrides.get(slave, {}))
        return _register_spec(merged, f"override for slave {slave} on bus '{bus.name}'")

    def all_points(self) -> list[int]:
        """Every point in a fixed order: the serial buses in file order, then the LabJack channels.

        This order defines the Modbus TCP register map (register N is point N of this list) and the push order.
        """
        points = [slave for bus in self.buses for slave in bus.slaves]
        points += [ch.point for lj in self.labjacks for ch in lj.channels]
        return points


# --------------------------------------------------------------------------------------------------------------------
# Reading and checking
# --------------------------------------------------------------------------------------------------------------------

def load_config(path: Path | str) -> GatewayConfig:
    """Read the YAML file and return checked settings. Raises ``ConfigError`` with the file name and the problem."""
    path = Path(path)
    try:
        with open(path, encoding="utf-8") as handle:
            raw = yaml.safe_load(handle)
    except OSError as exc:
        raise ConfigError(f"{path}: cannot read: {exc}") from exc
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path}: not valid YAML: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"{path}: the file must hold a mapping of settings")
    try:
        return parse_config(raw)
    except ConfigError as exc:
        raise ConfigError(f"{path}: {exc}") from exc


def parse_config(raw: dict) -> GatewayConfig:
    """Turn the loaded YAML mapping into ``GatewayConfig`` (separate from file reading so tests can pass dicts)."""
    serial = _section(raw, "serial")
    buses = tuple(_parse_bus(name, body) for name, body in serial.items())
    if not buses and not raw.get("labjack"):
        raise ConfigError("nothing to read: define at least one serial bus or one labjack")
    register = _register_spec(_section(raw, "register"), "register")
    polling_raw = _section(raw, "polling")
    polling = Polling(
        interval_s=_positive(polling_raw, "interval_s", "polling"),
        timeout_ms=int(_positive(polling_raw, "timeout_ms", "polling")),
        retries=_non_negative_int(polling_raw, "retries", "polling"),
    )
    labjacks = tuple(_parse_labjack(entry) for entry in (raw.get("labjack") or []))
    config = GatewayConfig(
        buses=buses, register=register, polling=polling,
        max_valid_c=float(raw.get("max_valid_c", 1500)),
        labjacks=labjacks,
        tcp=_parse_tcp(raw.get("modbus_tcp") or {}),
        push=_parse_push(raw.get("push") or {}),
        logging=_parse_logging(raw.get("logging") or {}),
    )
    points = config.all_points()
    duplicates = sorted({p for p in points if points.count(p) > 1})
    if duplicates:
        raise ConfigError(f"point numbers used twice (they would share one reading): {duplicates}")
    return config


def _section(raw: dict, key: str) -> dict:
    value = raw.get(key)
    if not isinstance(value, dict):
        raise ConfigError(f"missing or empty section '{key}'")
    return value


def _positive(body: dict, key: str, where: str) -> float:
    try:
        value = float(body[key])
    except (KeyError, TypeError, ValueError):
        raise ConfigError(f"{where}.{key} is missing or not a number") from None
    if value <= 0:
        raise ConfigError(f"{where}.{key} must be above 0, not {value}")
    return value


def _non_negative_int(body: dict, key: str, where: str) -> int:
    try:
        value = int(body[key])
    except (KeyError, TypeError, ValueError):
        raise ConfigError(f"{where}.{key} is missing or not a whole number") from None
    if value < 0:
        raise ConfigError(f"{where}.{key} must not be negative, not {value}")
    return value


def _register_spec(body: dict, where: str) -> RegisterSpec:
    try:
        spec = RegisterSpec(address=int(body["address"]), function_code=int(body["function_code"]),
                            scale=float(body.get("scale", 1.0)))
    except (KeyError, TypeError, ValueError):
        raise ConfigError(f"{where}: needs a numeric address and function_code") from None
    if spec.function_code not in READ_ONLY_FUNCTIONS:
        raise ConfigError(f"{where}: function_code must be 3 or 4 (read-only functions), not {spec.function_code}")
    if spec.scale == 0:
        raise ConfigError(f"{where}: scale must not be 0")
    return spec


def _parse_bus(name: str, body: dict) -> SerialBus:
    where = f"serial.{name}"
    if not isinstance(body, dict):
        raise ConfigError(f"{where} must be a mapping")
    for key in ("port", "baudrate", "parity", "data_bits", "stop_bits", "slaves"):
        if key not in body:
            raise ConfigError(f"{where} is missing '{key}'")
    parity = str(body["parity"]).upper()
    if parity not in ("N", "E", "O"):
        raise ConfigError(f"{where}.parity must be N, E or O, not {body['parity']!r}")
    slaves = body["slaves"]
    if not isinstance(slaves, list) or not slaves or not all(isinstance(s, int) and 1 <= s <= 247 for s in slaves):
        raise ConfigError(f"{where}.slaves must be a list of Modbus addresses 1 to 247")
    if len(set(slaves)) != len(slaves):
        raise ConfigError(f"{where}.slaves lists an address twice")
    overrides = {int(k): dict(v) for k, v in (body.get("slave_overrides") or {}).items()}
    unknown = sorted(set(overrides) - set(slaves))
    if unknown:
        raise ConfigError(f"{where}.slave_overrides names slaves not on the bus: {unknown}")
    return SerialBus(
        name=str(name), port=str(body["port"]), baudrate=int(body["baudrate"]), parity=parity,
        data_bits=int(body["data_bits"]), stop_bits=int(body["stop_bits"]), slaves=tuple(slaves),
        stagger_ms=_non_negative_int(body, "stagger_ms", where) if "stagger_ms" in body else 0,
        slave_overrides=overrides,
    )


def _parse_labjack(entry: dict) -> LabJackConfig:
    if not isinstance(entry, dict):
        raise ConfigError("each labjack entry must be a mapping")
    name = str(entry.get("name", "")) or "labjack"
    where = f"labjack '{name}'"
    host, _, port_text = str(entry.get("host", "")).partition(":")
    if not host:
        raise ConfigError(f"{where}: host is missing (use host:port)")
    channels = tuple(LabJackChannel(point=int(c["point"]), register=int(c["register"]))
                     for c in entry.get("channels") or [])
    if not channels:
        raise ConfigError(f"{where}: no channels")
    return LabJackConfig(
        name=name, host=host, port=int(port_text) if port_text else 502, channels=channels,
        poll_interval_s=_positive(entry, "poll_interval_s", where),
        timeout_ms=int(_positive(entry, "timeout_ms", where)),
        enabled=bool(entry.get("enabled", True)),
    )


def _parse_tcp(body: dict) -> TcpServerConfig:
    listen = str(body.get("listen", ""))
    if not listen:
        return TcpServerConfig(host="", port=0, enabled=False)
    host, _, port_text = listen.rpartition(":")
    try:
        port = int(port_text)
    except ValueError:
        raise ConfigError(f"modbus_tcp.listen must look like 0.0.0.0:1502, not {listen!r}") from None
    if not 1 <= port <= 65535:
        raise ConfigError(f"modbus_tcp.listen port must be 1 to 65535, not {port}")
    return TcpServerConfig(host=host or "0.0.0.0", port=port, enabled=bool(body.get("enabled", True)))


def _parse_push(body: dict) -> PushConfig:
    url = str(body.get("url", "") or "")
    if url and not url.startswith(("http://", "https://")):
        raise ConfigError(f"push.url must start with http:// or https://, not {url!r}")
    return PushConfig(
        url=url,
        api_key=os.environ.get(API_KEY_ENV) or str(body.get("api_key", "") or ""),
        interval_s=float(body.get("interval_s", 60)),
        timeout_s=float(body.get("timeout_s", 10)),
    )


def _parse_logging(body: dict) -> LoggingConfig:
    level = str(body.get("level", "info")).lower()
    if level not in LOG_LEVELS:
        raise ConfigError(f"logging.level must be one of {LOG_LEVELS}, not {level!r}")
    return LoggingConfig(level=level, file=str(body.get("file", "") or ""))
