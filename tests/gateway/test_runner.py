"""Stage 6 tests: the whole gateway running on simulated hardware, end to end."""

import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
import yaml
from pymodbus.client import ModbusTcpClient

from gateway import runner
from gateway.config import parse_config
from gateway.runner import Gateway, main
from gateway.sim import SimulatedMeterBus

SHIPPED = Path(__file__).resolve().parents[2] / "gateway" / "config.yaml"


def shipped_raw():
    return yaml.safe_load(SHIPPED.read_text(encoding="utf-8"))


def wait_for(condition, seconds=10.0):
    waiter = threading.Event()
    for _ in range(int(seconds / 0.05)):
        if condition():
            return True
        waiter.wait(0.05)
    return False


class Receiver:
    def __init__(self):
        self.bodies = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                outer.bodies.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args):
                pass

        self.httpd = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/t"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def test_whole_gateway_runs_on_simulated_hardware_end_to_end():
    receiver = Receiver()
    raw = shipped_raw()
    raw["labjack"][0]["enabled"] = True
    raw["push"].update(url=receiver.url, interval_s=0.1)
    gateway = Gateway(parse_config(raw), simulate=True)
    gateway.start()
    try:
        assert wait_for(lambda: gateway.good_points()[0] >= 30 and receiver.bodies)
        # serial points: every other slave answers in the simulation
        assert gateway.store.get(1).temp_c is not None and gateway.store.get(2).temp_c is None
        assert gateway.store.get(100).temp_c == 20.0                  # simulated LabJack channel 0
        # Modbus TCP: register 0 is point 1
        client = ModbusTcpClient("127.0.0.1", port=gateway.tcp.bound_port, timeout=2)
        assert client.connect()
        registers = client.read_holding_registers(0, count=2, device_id=1).registers
        client.close()
        assert registers[0] == int(gateway.store.get(1).temp_c) and registers[1] == 0
        # push: all points listed, null where there is no reading
        body = receiver.bodies[-1]
        assert [r["point"] for r in body["readings"]] == gateway.points
        assert body["readings"][0]["temp_c"] is not None and body["readings"][1]["temp_c"] is None
    finally:
        gateway.stop()
        receiver.close()
    assert not any(t.is_alive() for t in gateway._threads)           # every thread ended


def test_disabled_labjacks_are_not_polled():
    gateway = Gateway(parse_config(shipped_raw()), simulate=True)
    assert gateway.labjack_pollers == []
    assert len(gateway.points) == 31 + 30 + 12                       # their points still hold register places


def test_no_push_thread_when_url_is_empty_and_tcp_can_be_off():
    raw = shipped_raw()
    del raw["modbus_tcp"]
    gateway = Gateway(parse_config(raw), simulate=True)
    gateway.start()
    try:
        assert gateway.tcp is None
        assert "push" not in [t.name for t in gateway._threads]
    finally:
        gateway.stop()


def test_tcp_port_in_use_is_logged_and_the_rest_keeps_running(monkeypatch, caplog):
    def refuse(*args, **kwargs):
        raise OSError("address already in use")

    monkeypatch.setattr(runner, "ModbusTcpServer", refuse)
    gateway = Gateway(parse_config(shipped_raw()), simulate=True)
    gateway.start()
    try:
        assert gateway.tcp is None
        assert wait_for(lambda: gateway.good_points()[0] > 0)
        assert "could not listen" in caplog.text
    finally:
        gateway.stop()


def test_stop_ends_threads_even_while_a_bus_is_in_a_long_pause():
    gateway = Gateway(parse_config(shipped_raw()))                  # real timing: 2 s pause between west meters
    sims = {b.name: SimulatedMeterBus() for b in gateway.cfg.buses}
    for poller in gateway.serial_pollers:
        poller.make_client = lambda bus, polling: sims[bus.name]
        gateway._spawn(poller.run, poller.bus.name)
    assert wait_for(lambda: gateway.good_points()[0] > 0)           # scanning has begun
    gateway.stop(timeout_s=5)                                       # must not wait out the 2 s pauses
    assert not any(t.is_alive() for t in gateway._threads)


def test_table_shows_values_errors_and_unread_points():
    gateway = Gateway(parse_config(shipped_raw()), simulate=True)
    gateway.store.set(1, 292.0)
    gateway.store.set_error(2, "no response")
    lines = gateway.table()
    assert "292.0 C" in lines[0] and "NO VALUE  (no response)" in lines[1] and "not read" in lines[2]
    assert lines[-1].startswith("1 of ")


def test_main_check_and_bad_config(tmp_path, capsys):
    assert main(["--config", str(SHIPPED), "--check"]) == 0
    assert "settings ok: 2 serial buses" in capsys.readouterr().out
    bad = tmp_path / "bad.yaml"
    bad.write_text("serial: {}\n", encoding="utf-8")
    assert main(["--config", str(bad), "--check"]) == 2
    assert "settings error" in capsys.readouterr().err
    assert main(["--config", str(tmp_path / "missing.yaml")]) == 2


def test_main_once_simulated_prints_a_table(capsys):
    assert main(["--config", str(SHIPPED), "--simulate", "--once"]) == 0
    out = capsys.readouterr().out
    assert "point   1:" in out and "points have a good reading" in out


def test_main_once_with_nothing_readable_exits_1(tmp_path, capsys):
    raw = shipped_raw()
    for bus in raw["serial"].values():
        bus["port"] = str(tmp_path / "no-such-port")
        bus["slaves"] = bus["slaves"][:2]
        bus["slave_overrides"] = {}
    raw["labjack"] = []
    config = tmp_path / "cfg.yaml"
    config.write_text(yaml.safe_dump(raw), encoding="utf-8")
    assert main(["--config", str(config), "--once"]) == 1
    assert "cannot open" in capsys.readouterr().out


def test_simulation_config_speeds_up_timing_only():
    cfg = parse_config(shipped_raw())
    fast = runner.simulation_config(cfg)
    assert fast.polling.interval_s == 5 and all(b.stagger_ms == 20 for b in fast.buses)
    assert fast.buses[0].slaves == cfg.buses[0].slaves


@pytest.mark.parametrize("level, expected", [("info", logging.CRITICAL), ("warn", logging.CRITICAL), ("debug", logging.DEBUG)])
def test_pymodbus_is_quiet_unless_debugging(level, expected):
    runner.setup_logging(level)
    assert logging.getLogger("pymodbus").level == expected
    assert logging.getLogger().level == runner.LOG_LEVELS[level]
