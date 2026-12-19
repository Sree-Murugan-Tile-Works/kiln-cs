"""Tests for tools/adam4561/scan_test.py with a simulated Modbus device (no hardware, no serial port)."""

from types import SimpleNamespace

import pytest
from pymodbus.exceptions import ModbusIOException

from tools.adam4561 import scan_test as st


class FakeResponse:
    def __init__(self, registers=None, error=False):
        self.registers = registers or []
        self._error = error

    def isError(self):
        return self._error


class FakeMeterBus:
    """Simulated RS-485 bus. ``values`` maps (slave, address) to a register value; a missing key means no reply."""

    def __init__(self, values, connect_ok=True, raise_for=()):
        self.values = values
        self.connect_ok = connect_ok
        self.raise_for = set(raise_for)
        self.calls = []
        self.closed = False

    def connect(self):
        return self.connect_ok

    def close(self):
        self.closed = True

    def _read(self, address, count=1, device_id=1):
        self.calls.append((device_id, address, count))
        if device_id in self.raise_for:
            raise ModbusIOException("no response from slave")
        if (device_id, address) not in self.values:
            return FakeResponse(error=True)
        return FakeResponse([self.values[(device_id, address)]])

    read_holding_registers = _read
    read_input_registers = _read


def small_config():
    """East: slaves 1, 2, 25 (25 is overridden to address 256). West: slaves 31, 32."""
    bus = {"baudrate": 9600, "parity": "E", "data_bits": 8, "stop_bits": 1, "stagger_ms": 100}
    return {
        "buses": {
            "east": {**bus, "port": "/dev/kiln-east", "slaves": [1, 2, 25], "slave_overrides": {25: {"address": 256}}},
            "west": {**bus, "port": "/dev/kiln-west", "slaves": [31, 32]},
        },
        "register": {"address": 128, "function_code": 3, "scale": 1.0},
        "polling": {"timeout_ms": 500, "retries": 1},
        "max_valid_c": 1500,
    }


# ---- configuration -------------------------------------------------------------------------------------------------

def test_shipped_config_matches_the_old_go_gateway():
    cfg = st.load_config()
    east, west = cfg["buses"]["east"], cfg["buses"]["west"]
    assert (east["baudrate"], east["parity"], east["data_bits"], east["stop_bits"]) == (9600, "E", 8, 1)
    assert east["slaves"] == list(range(1, 31)) + [61]
    assert west["slaves"] == list(range(31, 61))
    assert cfg["register"] == {"address": 128, "function_code": 3, "scale": 1.0}
    assert st.register_for(cfg, east, 25).address == 256
    assert st.register_for(cfg, west, 46).address == 256
    assert st.register_for(cfg, east, 1).address == 128


def test_load_config_rejects_a_missing_section(tmp_path):
    path = tmp_path / "bad.yaml"
    path.write_text("buses: {}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing"):
        st.load_config(path)


def test_load_config_rejects_a_write_function_code(tmp_path):
    import yaml

    cfg = st.load_config()
    cfg["register"]["function_code"] = 16
    path = tmp_path / "bad.yaml"
    path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    with pytest.raises(ValueError, match="read-only"):
        st.load_config(path)


def test_apply_overrides_changes_a_copy_only():
    cfg = small_config()
    changed = st.apply_overrides(cfg, east_port="COM3", west_port="COM4", stagger_ms=0)
    assert changed["buses"]["east"]["port"] == "COM3"
    assert changed["buses"]["west"]["stagger_ms"] == 0
    assert cfg["buses"]["east"]["port"] == "/dev/kiln-east"


# ---- reading one meter ---------------------------------------------------------------------------------------------

def test_read_meter_returns_the_temperature():
    bus = FakeMeterBus({(1, 128): 850})
    reading = st.read_meter(bus, 1, st.RegisterSpec(128, 3, 1.0), retries=1, max_valid_c=1500)
    assert reading.value_c == 850.0 and reading.error is None and not reading.open_thermocouple


def test_read_meter_applies_the_scale():
    bus = FakeMeterBus({(1, 128): 8500})
    reading = st.read_meter(bus, 1, st.RegisterSpec(128, 3, 0.1), retries=0, max_valid_c=1500)
    assert reading.value_c == pytest.approx(850.0)


def test_read_meter_flags_an_open_thermocouple():
    bus = FakeMeterBus({(1, 128): 2304})
    reading = st.read_meter(bus, 1, st.RegisterSpec(128, 3, 1.0), retries=0, max_valid_c=1500)
    assert reading.value_c == 2304.0 and reading.open_thermocouple


def test_read_meter_limit_is_inclusive_of_1500():
    bus = FakeMeterBus({(1, 128): 1500})
    assert not st.read_meter(bus, 1, st.RegisterSpec(128, 3, 1.0), 0, 1500).open_thermocouple


def test_read_meter_reports_no_reply_and_tries_again():
    bus = FakeMeterBus({}, raise_for={1})
    reading = st.read_meter(bus, 1, st.RegisterSpec(128, 3, 1.0), retries=2, max_valid_c=1500)
    assert reading.value_c is None and "no response" in reading.error
    assert len(bus.calls) == 3  # first try plus two retries


def test_read_meter_reports_a_modbus_error_reply():
    bus = FakeMeterBus({})  # slave answers, but not for this address
    reading = st.read_meter(bus, 7, st.RegisterSpec(128, 3, 1.0), retries=0, max_valid_c=1500)
    assert reading.error is not None


def test_read_meter_function_4_uses_input_registers():
    bus = FakeMeterBus({(1, 128): 20})
    bus.read_holding_registers = lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not use function 3"))
    assert st.read_meter(bus, 1, st.RegisterSpec(128, 4, 1.0), 0, 1500).value_c == 20.0


# ---- stages --------------------------------------------------------------------------------------------------------

def port_info(device, description="USB Serial Port", manufacturer=None, vid=0x1234, pid=0x5678):
    return SimpleNamespace(device=device, description=description, manufacturer=manufacturer, product=None, vid=vid, pid=pid)


def test_detect_passes_when_both_ports_exist_and_counts_adam_devices():
    ports = [port_info("/dev/ttyUSB0", "ADAM-4561"), port_info("/dev/ttyUSB1", "x", manufacturer="Advantech")]
    result = st.stage_detect(small_config(), "both", list_ports=lambda: ports, path_exists=lambda p: p.startswith("/dev/kiln-"))
    assert result.ok
    assert any("ADAM converters: 2" in line for line in result.lines)


def test_detect_fails_and_explains_when_a_port_is_missing():
    result = st.stage_detect(small_config(), "both", list_ports=lambda: [], path_exists=lambda p: p.endswith("east"))
    assert not result.ok
    assert any("west port /dev/kiln-west: NOT FOUND" in line for line in result.lines)


def test_open_passes_and_closes_each_port():
    handles = []

    def open_port(bus):
        handle = SimpleNamespace(closed=False, close=lambda: handles.append(bus["port"]))
        return handle

    result = st.stage_open(small_config(), "both", open_port=open_port)
    assert result.ok and handles == ["/dev/kiln-east", "/dev/kiln-west"]


def test_open_fails_on_a_permission_error():
    def open_port(bus):
        raise PermissionError("[Errno 13] Permission denied")

    result = st.stage_open(small_config(), "east", open_port=open_port)
    assert not result.ok and any("dialout" in line for line in result.lines)


def test_one_reads_the_first_slave_of_each_bus_by_default():
    buses = {"/dev/kiln-east": FakeMeterBus({(1, 128): 700}), "/dev/kiln-west": FakeMeterBus({(31, 128): 650})}
    result = st.stage_one(small_config(), "both", None, make_client=lambda bus, polling: buses[bus["port"]])
    assert result.ok
    assert buses["/dev/kiln-east"].calls[0][0] == 1 and buses["/dev/kiln-west"].calls[0][0] == 31
    assert all(b.closed for b in buses.values())


def test_one_fails_when_the_meter_does_not_answer():
    result = st.stage_one(small_config(), "east", 9, make_client=lambda bus, polling: FakeMeterBus({}))
    assert not result.ok


def test_one_fails_when_the_client_cannot_connect():
    result = st.stage_one(small_config(), "east", None, make_client=lambda bus, polling: FakeMeterBus({}, connect_ok=False))
    assert not result.ok and any("could not connect" in line for line in result.lines)


def test_full_scan_uses_overrides_staggers_and_summarises():
    east = FakeMeterBus({(1, 128): 500, (2, 128): 2304, (25, 256): 480})  # slave 25 only answers at 256
    sleeps = []
    result = st.stage_full(small_config(), "east", make_client=lambda bus, polling: east, sleep=sleeps.append)
    assert result.ok
    assert sleeps == [0.1, 0.1]  # between meters, not before the first
    assert (25, 256, 1) in east.calls
    summary = result.lines[0]
    assert "3 replied" in summary and "0 no reply" in summary and "1 above 1500" in summary
    assert any("open thermocouple" in line for line in result.lines)


def test_full_scan_lists_silent_meters_but_still_passes_if_some_answer():
    west = FakeMeterBus({(31, 128): 600})
    result = st.stage_full(small_config(), "west", make_client=lambda bus, polling: west, sleep=lambda s: None)
    assert result.ok and "1 replied, 1 no reply" in result.lines[0]


def test_full_scan_fails_when_nothing_answers():
    result = st.stage_full(small_config(), "west", make_client=lambda bus, polling: FakeMeterBus({}), sleep=lambda s: None)
    assert not result.ok


# ---- running the stages --------------------------------------------------------------------------------------------

def test_run_stages_stops_at_the_first_failure():
    printed = []
    ok = st.run_stages(["detect", "open"], small_config(), "both", None, printed.append,
                       list_ports=lambda: [], path_exists=lambda p: False)
    assert not ok
    assert "== detect: FAIL" in printed and not any("stage: open" in line for line in printed)


def test_main_returns_nonzero_when_the_ports_are_missing():
    # Port names that exist on no machine; the real OS port list is used, so this also exercises list_serial_ports.
    assert st.main(["--stage", "detect", "--east-port", "/dev/none-east", "--west-port", "/dev/none-west"]) == 1
