"""Stage 3 tests: the LabJack poller against a simulated LabJack (no hardware, no network)."""

import copy
import math
import threading
from pathlib import Path

import pytest
import yaml

from gateway.config import parse_config
from gateway.labjack_poller import LabJackPoller, decode_float32
from gateway.sim import SimulatedLabJack
from gateway.store import Store

SHIPPED = Path(__file__).resolve().parents[2] / "gateway" / "config.yaml"


def lj_cfg():
    raw = yaml.safe_load(SHIPPED.read_text(encoding="utf-8"))
    raw["labjack"][0]["enabled"] = True
    return parse_config(copy.deepcopy(raw)).labjacks[0]      # room18_profile: points 100..106, registers 7000..7024


def poller_for(sim, stop=None):
    store = Store()
    return LabJackPoller(lj_cfg(), store, stop or threading.Event(), make_client=lambda cfg: sim), store


@pytest.mark.parametrize("registers, expected", [
    ([0x41C8, 0x0000], 25.0),
    ([0xC1C8, 0x0000], -25.0),
    ([0x0000, 0x0000], 0.0),
])
def test_decode_float32_is_big_endian_high_word_first(registers, expected):
    assert decode_float32(registers) == expected


@pytest.mark.parametrize("registers", [[0x7FC0, 0], [0x7F80, 0], [0xFF80, 0], [1], [1, 2, 3]])
def test_decode_rejects_nan_inf_and_wrong_length(registers):
    with pytest.raises(ValueError):
        decode_float32(registers)


def test_scan_stores_rounded_values_and_reads_with_unit_id_0():
    sim = SimulatedLabJack({7000 + 4 * i: 20.0 + i + 0.04 for i in range(7)})
    poller, store = poller_for(sim)
    summary = poller.scan_once()
    assert (summary.ok, summary.errors) == (7, 0)
    assert store.get(100).temp_c == 20.0 and store.get(103).temp_c == 23.0     # 23.04 -> 23.0
    assert {call[0] for call in sim.calls} == {0} and all(call[2] == 2 for call in sim.calls)
    assert not sim.connected                                                    # closed after the scan


def test_one_bad_channel_does_not_stop_the_others():
    values = {7000 + 4 * i: 30.0 for i in range(7)}
    values[7008] = math.nan                          # point 102: open thermocouple
    del values[7016]                                 # point 104: device refuses
    poller, store = poller_for(SimulatedLabJack(values))
    summary = poller.scan_once()
    assert (summary.ok, summary.errors) == (5, 2)
    assert store.get(102).temp_c is None and "broken" in store.get(102).error
    assert store.get(104).temp_c is None and "error reply" in store.get(104).error
    assert store.get(106).temp_c == 30.0


def test_unreachable_labjack_marks_every_channel_and_does_not_raise():
    poller, store = poller_for(SimulatedLabJack(connect_ok=False))
    summary = poller.scan_once()
    assert (summary.ok, summary.errors) == (0, 7)
    assert all(store.get(p).error.startswith("connect:") for p in range(100, 107))


def test_oserror_on_connect_is_handled():
    class Broken(SimulatedLabJack):
        def connect(self):
            raise OSError("network is unreachable")

    poller, store = poller_for(Broken())
    poller.scan_once()
    assert "network is unreachable" in store.get(100).error


def test_stop_event_ends_the_scan_between_channels():
    stop = threading.Event()
    stop.set()
    sim = SimulatedLabJack({7000: 1.0})
    poller, store = poller_for(sim, stop)
    poller.scan_once()
    assert sim.calls == [] and not sim.connected


def test_run_loop_keeps_going_after_an_unexpected_error():
    stop = threading.Event()
    sim = SimulatedLabJack({7000 + 4 * i: 1.0 for i in range(7)})
    poller, store = poller_for(sim, stop)
    real = poller.scan_once
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("boom")
        result = real()
        stop.set()
        return result

    poller.scan_once = flaky
    poller.cfg = poller.cfg.__class__(**{**poller.cfg.__dict__, "poll_interval_s": 0.01})
    poller.run()
    assert calls["n"] == 2 and store.get(100).temp_c == 1.0
