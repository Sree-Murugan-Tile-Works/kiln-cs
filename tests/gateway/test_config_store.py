"""Stage 1 tests: gateway settings and the reading store (pure logic, no hardware)."""

import copy
import threading
from pathlib import Path

import pytest
import yaml

from gateway import config as cfgmod
from gateway.config import ConfigError, load_config, parse_config
from gateway.store import Store

SHIPPED_CONFIG = Path(__file__).resolve().parents[2] / "gateway" / "config.yaml"


@pytest.fixture
def raw():
    """The shipped settings as a plain dict, for tests to break one thing at a time."""
    return yaml.safe_load(SHIPPED_CONFIG.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- config

def test_shipped_config_loads_with_old_gateway_values():
    cfg = load_config(SHIPPED_CONFIG)
    east, west = cfg.buses
    assert (east.name, west.name) == ("east", "west")
    assert (east.baudrate, east.parity, east.data_bits, east.stop_bits) == (9600, "E", 8, 1)
    assert east.slaves[:3] == (1, 2, 3) and east.slaves[-1] == 61 and len(east.slaves) == 31
    assert west.slaves == tuple(range(31, 61))
    assert (east.stagger_ms, west.stagger_ms) == (500, 2000)
    assert cfg.register.address == 128 and cfg.register.function_code == 3
    assert (cfg.polling.interval_s, cfg.polling.timeout_ms, cfg.polling.retries) == (60, 500, 1)
    assert cfg.max_valid_c == 1500
    assert len(cfg.labjacks) == 2 and cfg.labjacks[0].channels[0].register == 7000


def test_slave_override_applies_only_to_that_slave():
    cfg = load_config(SHIPPED_CONFIG)
    east = cfg.buses[0]
    assert cfg.register_for(east, 25).address == 256
    assert cfg.register_for(east, 24).address == 128
    assert cfg.register_for(east, 25).function_code == 3      # rest inherited


def test_all_points_order_is_serial_buses_then_labjacks():
    points = load_config(SHIPPED_CONFIG).all_points()
    assert points[:3] == [1, 2, 3]
    assert points[30:32] == [61, 31]            # east ends with 61, west starts with 31
    assert points[-1] == 204 and len(points) == 31 + 30 + 7 + 5


def test_missing_file_and_bad_yaml_are_config_errors(tmp_path):
    with pytest.raises(ConfigError, match="cannot read"):
        load_config(tmp_path / "nope.yaml")
    bad = tmp_path / "bad.yaml"
    bad.write_text("serial: [unclosed", encoding="utf-8")
    with pytest.raises(ConfigError, match="not valid YAML"):
        load_config(bad)
    bad.write_text("- just\n- a list\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="mapping"):
        load_config(bad)


@pytest.mark.parametrize("change, message", [
    (lambda r: r["serial"]["east"].pop("port"), "missing 'port'"),
    (lambda r: r["serial"]["east"].update(parity="X"), "parity"),
    (lambda r: r["serial"]["east"].update(slaves=[]), "slaves"),
    (lambda r: r["serial"]["east"].update(slaves=[1, 1]), "twice"),
    (lambda r: r["serial"]["east"].update(slaves=[0, 1]), "1 to 247"),
    (lambda r: r["serial"]["east"]["slave_overrides"].update({99: {"address": 1}}), "not on the bus"),
    (lambda r: r["register"].update(function_code=6), "read-only"),
    (lambda r: r["register"].update(function_code=16), "read-only"),
    (lambda r: r["register"].update(scale=0), "scale"),
    (lambda r: r["polling"].update(interval_s=0), "above 0"),
    (lambda r: r["polling"].update(retries=-1), "negative"),
    (lambda r: r["polling"].pop("timeout_ms"), "timeout_ms"),
    (lambda r: r["modbus_tcp"].update(listen="nonsense"), "listen"),
    (lambda r: r["modbus_tcp"].update(listen="0.0.0.0:99999"), "1 to 65535"),
    (lambda r: r["push"].update(url="ftp://x"), "http"),
    (lambda r: r["logging"].update(level="loud"), "level"),
    (lambda r: r["labjack"][0].update(host=""), "host"),
    (lambda r: r["labjack"][0].update(channels=[]), "no channels"),
    (lambda r: r["labjack"][0]["channels"].append({"point": 1, "register": 7028}), "used twice"),
    (lambda r: r["serial"]["west"]["slaves"].append(5), "used twice"),
])
def test_bad_settings_are_refused_with_a_clear_message(raw, change, message):
    broken = copy.deepcopy(raw)
    change(broken)
    with pytest.raises(ConfigError, match=message):
        parse_config(broken)


def test_nothing_to_read_is_refused(raw):
    raw["serial"] = {}
    raw["labjack"] = []
    with pytest.raises(ConfigError, match="nothing to read"):
        parse_config(raw)


def test_tcp_server_can_be_switched_off_by_leaving_out_the_section(raw):
    del raw["modbus_tcp"]
    assert parse_config(raw).tcp.enabled is False


def test_api_key_comes_from_the_environment_when_set(raw, monkeypatch):
    raw["push"]["api_key"] = "from-file"
    monkeypatch.delenv(cfgmod.API_KEY_ENV, raising=False)
    assert parse_config(raw).push.api_key == "from-file"
    monkeypatch.setenv(cfgmod.API_KEY_ENV, "from-env")
    assert parse_config(raw).push.api_key == "from-env"


def test_labjack_host_without_port_defaults_to_502(raw):
    raw["labjack"][0]["host"] = "10.0.0.5"
    assert parse_config(raw).labjacks[0].port == 502


# ---------------------------------------------------------------- store

def test_store_set_get_and_error_clears_the_value():
    now = [100.0]
    store = Store(clock=lambda: now[0])
    assert store.get(7) is None
    store.set(7, 42.5)
    reading = store.get(7)
    assert (reading.temp_c, reading.read_time, reading.error) == (42.5, 100.0, "")
    now[0] = 160.0
    store.set_error(7, "timeout")
    reading = store.get(7)
    assert (reading.temp_c, reading.read_time, reading.error) == (None, 160.0, "timeout")


def test_snapshot_is_a_copy():
    store = Store()
    store.set(1, 10)
    snap = store.snapshot()
    store.set(2, 20)
    assert set(snap) == {1} and set(store.snapshot()) == {1, 2}


@pytest.mark.parametrize("temp, scale, expected", [
    (292.0, 1.0, 292), (292.9, 1.0, 292), (100.0, 0.1, 1000), (50.0, 0, 50),
    (-5.0, 1.0, 0), (70000.0, 1.0, 65535),
])
def test_register_value_truncates_and_clamps(temp, scale, expected):
    store = Store()
    store.set(1, temp)
    assert store.register_value(1, scale) == expected


def test_register_value_is_zero_for_unknown_or_failed_points():
    store = Store()
    assert store.register_value(5) == 0
    store.set_error(5, "x")
    assert store.register_value(5) == 0


def test_store_survives_concurrent_writers():
    store = Store()

    def writer(base):
        for i in range(500):
            store.set(base + i % 10, float(i))
            store.set_error(base + 100 + i % 10, "e")
            store.snapshot()

    threads = [threading.Thread(target=writer, args=(b * 1000,)) for b in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(store.snapshot()) == 6 * 20
