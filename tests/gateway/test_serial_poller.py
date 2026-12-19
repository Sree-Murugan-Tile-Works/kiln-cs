"""Stage 2 tests: the serial poller against a simulated RS-485 bus (no hardware)."""

import copy
import threading
from pathlib import Path

import pytest
import yaml

from gateway.config import parse_config
from gateway.rtu import read_meter
from gateway.serial_poller import SerialPoller
from gateway.sim import SimulatedMeterBus
from gateway.store import Store

SHIPPED = Path(__file__).resolve().parents[2] / "gateway" / "config.yaml"


def small_cfg(**bus_changes):
    """East: slaves 1, 2, 25 (25 overridden to address 256). West: 31, 32. No LabJacks, fast timing."""
    raw = yaml.safe_load(SHIPPED.read_text(encoding="utf-8"))
    raw["serial"]["east"].update(slaves=[1, 2, 25], stagger_ms=100, slave_overrides={25: {"address": 256}})
    raw["serial"]["west"].update(slaves=[31, 32], stagger_ms=100, slave_overrides={})
    raw["serial"]["east"].update(bus_changes)
    raw["labjack"] = []
    return parse_config(copy.deepcopy(raw))


class RecordingEvent(threading.Event):
    """A stop event whose ``wait`` records the pauses instead of sleeping."""

    def __init__(self):
        super().__init__()
        self.waits = []

    def wait(self, timeout=None):
        self.waits.append(timeout)
        return self.is_set()


def make_poller(cfg, bus_sim, store=None, stop=None):
    store = store or Store()
    stop = stop or RecordingEvent()
    poller = SerialPoller(cfg.buses[0], cfg, store, stop, make_client=lambda bus, polling: bus_sim)
    return poller, store, stop


def test_scan_stores_values_and_uses_the_override_address():
    cfg = small_cfg()
    sim = SimulatedMeterBus(value_fn=lambda slave, address: {(1, 128): 292, (2, 128): 280, (25, 256): 77}.get((slave, address)))
    poller, store, stop = make_poller(cfg, sim)
    summary = poller.scan_once()
    assert (summary.replied, summary.no_reply, summary.open_thermocouple) == (3, 0, 0)
    assert [store.get(p).temp_c for p in (1, 2, 25)] == [292.0, 280.0, 77.0]
    assert (25, 256, 1) in sim.calls and (25, 128, 1) not in sim.calls
    assert stop.waits == [0.1, 0.1]                       # stagger between meters, not before the first


def test_silent_meter_gets_an_error_and_others_still_read():
    sim = SimulatedMeterBus(present={1, 25})
    poller, store, _ = make_poller(small_cfg(), sim)
    summary = poller.scan_once()
    assert (summary.replied, summary.no_reply) == (2, 1)
    assert store.get(2).temp_c is None and "no response" in store.get(2).error
    assert store.get(1).temp_c is not None


def test_failed_meter_clears_the_old_value():
    sim = SimulatedMeterBus()
    poller, store, _ = make_poller(small_cfg(), sim)
    poller.scan_once()
    assert store.get(1).temp_c is not None
    sim.present = {2, 25}
    poller.scan_once()
    assert store.get(1).temp_c is None


def test_open_thermocouple_is_an_error_not_a_temperature():
    sim = SimulatedMeterBus(value_fn=lambda slave, address: 2304 if slave == 2 else 50)
    poller, store, _ = make_poller(small_cfg(), sim)
    summary = poller.scan_once()
    assert (summary.replied, summary.open_thermocouple) == (2, 1)
    assert store.get(2).temp_c is None and "open thermocouple" in store.get(2).error


def test_port_that_will_not_open_marks_every_point_and_does_not_raise():
    poller, store, _ = make_poller(small_cfg(), SimulatedMeterBus(connect_ok=False))
    summary = poller.scan_once()
    assert (summary.replied, summary.no_reply) == (0, 3)
    assert all("cannot open" in store.get(p).error for p in (1, 2, 25))


def test_reconnects_when_the_port_was_closed_mid_scan():
    class ClosesAfterFirst(SimulatedMeterBus):
        def _read(self, address, count=1, device_id=1):
            result = super()._read(address, count, device_id)
            self.connected = False                        # like pymodbus closing after repeated misses
            return result
        read_holding_registers = _read

    sim = ClosesAfterFirst()
    poller, store, _ = make_poller(small_cfg(), sim)
    summary = poller.scan_once()
    assert summary.replied == 3                           # reconnected before the 2nd and 3rd read


def test_stop_during_the_pause_ends_the_scan_early():
    stop = threading.Event()
    sim = SimulatedMeterBus()
    poller, store, _ = make_poller(small_cfg(stagger_ms=5000), sim, stop=stop)
    stop.set()
    poller.scan_once()
    assert len(sim.calls) <= 1


def test_run_loop_survives_an_unexpected_error_and_stops_cleanly():
    cfg = small_cfg()
    stop = threading.Event()
    sim = SimulatedMeterBus()
    store = Store()
    poller = SerialPoller(cfg.buses[0], cfg, store, stop, make_client=lambda b, p: sim,
                          clock=iter(range(0, 1000, 70)).__next__)    # each tick looks like 70 s: no idle wait

    calls = {"n": 0}
    real_scan = poller.scan_once

    def flaky():
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("boom")
        if calls["n"] == 3:
            stop.set()
        return real_scan()

    poller.scan_once = flaky
    poller.run()
    assert calls["n"] == 3 and store.get(1) is not None
    assert not sim.connected                              # closed on exit


@pytest.mark.parametrize("value, flagged", [(1500, False), (1501, True)])
def test_limit_is_inclusive_of_1500(value, flagged):
    cfg = small_cfg()
    sim = SimulatedMeterBus(value_fn=lambda s, a: value)
    sim.connect()
    reading = read_meter(sim, 1, cfg.register_for(cfg.buses[0], 1), 0, cfg.max_valid_c)
    assert reading.open_thermocouple is flagged


def test_read_meter_only_uses_read_calls():
    sim = SimulatedMeterBus()
    sim.connect()
    cfg = small_cfg()
    read_meter(sim, 1, cfg.register_for(cfg.buses[0], 1), 1, cfg.max_valid_c)
    assert not any(name.startswith("write") for name in dir(sim))
