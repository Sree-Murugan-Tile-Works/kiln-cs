"""The systemd unit file keeps the settings the Pi relies on (read by eye on the Pi, so guard it here)."""

from pathlib import Path

UNIT = (Path(__file__).resolve().parents[2] / "gateway" / "kiln-gateway.service").read_text(encoding="utf-8")


def test_unit_runs_the_gateway_module_as_a_serial_user_and_restarts():
    assert "ExecStart=/home/admin/kiln-gateway/.venv/bin/python -m gateway --config" in UNIT
    assert "User=admin" in UNIT and "Group=dialout" in UNIT       # dialout is what allows /dev/ttyUSB*
    assert "Restart=always" in UNIT
    assert "WantedBy=multi-user.target" in UNIT
    assert "NoNewPrivileges=true" in UNIT


def test_api_key_is_never_written_in_the_unit_file():
    assert "KILN_GATEWAY_API_KEY=" not in UNIT.replace("# The optional file /etc/kiln-gateway.env can hold KILN_GATEWAY_API_KEY=...", "")
    assert "EnvironmentFile=-/etc/kiln-gateway.env" in UNIT
