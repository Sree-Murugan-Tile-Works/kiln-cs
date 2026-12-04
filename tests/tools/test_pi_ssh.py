"""Tests for tools/pi_ssh.py. No network: the SSH channel is a fake."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("pi_ssh", REPO / "tools" / "pi_ssh.py")
pi_ssh = importlib.util.module_from_spec(spec)
sys.modules["pi_ssh"] = pi_ssh  # dataclasses looks the module up by name
spec.loader.exec_module(pi_ssh)

PASSWORD = "s3cret-pw"


def write_secrets(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "secrets.yaml"
    path.write_text(text, encoding="utf-8")
    return path


GOOD_SECRETS = f"""
cm5:
  hostname: KILNpi
  ssh: admin@KILNpi.local
  username: admin
  password: "{PASSWORD}"
"""


# --- secrets ---------------------------------------------------------------

def test_load_login_uses_ssh_field_host(tmp_path):
    login = pi_ssh.load_login(write_secrets(tmp_path, GOOD_SECRETS))
    assert login == pi_ssh.PiLogin(host="KILNpi.local", user="admin", password=PASSWORD)


def test_load_login_host_override(tmp_path):
    login = pi_ssh.load_login(write_secrets(tmp_path, GOOD_SECRETS), host="192.168.100.20")
    assert login.host == "192.168.100.20"


def test_load_login_falls_back_to_hostname(tmp_path):
    text = 'cm5:\n  hostname: KILNpi\n  username: admin\n  password: "x"\n'
    assert pi_ssh.load_login(write_secrets(tmp_path, text)).host == "KILNpi"


def test_load_login_missing_file(tmp_path):
    with pytest.raises(pi_ssh.SecretsError, match="not found"):
        pi_ssh.load_login(tmp_path / "nope.yaml")


@pytest.mark.parametrize("text", [
    "",
    "other: 1\n",
    "cm5:\n  username: admin\n",
    'cm5:\n  password: "x"\n',
    'cm5:\n  username: admin\n  password: "x"\n',  # no host anywhere
])
def test_load_login_incomplete(tmp_path, text):
    with pytest.raises(pi_ssh.SecretsError):
        pi_ssh.load_login(write_secrets(tmp_path, text))


# --- safety rules ----------------------------------------------------------

@pytest.mark.parametrize("command", [
    "hostname",
    "ip -br a",
    "ip route",
    "nmcli device status",
    "nmcli connection show",
    "sudo nmcli device wifi list",
    "sudo nmcli device wifi connect LRL-Home password x",
    "sudo journalctl -u NetworkManager --no-pager -n 50",
    "cat /sys/class/net/eth0/carrier",
    "sudo ethtool eth0 | grep Link",
    "systemctl is-active ssh",
    "cat /etc/NetworkManager/NetworkManager.conf",
    # a harmless redirect must not combine with a later /etc path
    "ls /tmp 2>/dev/null; cat /etc/NetworkManager/conf.d/x.conf",
])
def test_ordinary_commands_allowed(command):
    pi_ssh.check_command(command)


@pytest.mark.parametrize("command", [
    "sudo nmcli connection modify kiln-direct ipv4.method auto",
    "sudo nmcli connection down LRL-Home",
    "sudo nmcli device disconnect wlan0",
    "sudo nmcli radio wifi off",
    "sudo ip link set eth0 down",
    "sudo ip addr add 10.0.0.1/24 dev eth0",
    "sudo nft add rule inet filter input drop",
    "sudo iptables -F",
    "sudo systemctl restart NetworkManager",
    "sudo systemctl stop ssh",
    "echo x | sudo tee /etc/ssh/sshd_config",
    "sudo sed -i s/a/b/ /etc/NetworkManager/NetworkManager.conf",
    "echo x > /etc/ssh/sshd_config",
    "sudo cp /tmp/x /etc/NetworkManager/conf.d/y.conf",
    "passwd",
    "sudo reboot",
    "sudo shutdown -h now",
])
def test_disruptive_commands_refused_without_flag(command):
    with pytest.raises(pi_ssh.CommandRefused, match="allow-network-change"):
        pi_ssh.check_command(command)


def test_disruptive_command_allowed_with_flag():
    pi_ssh.check_command("sudo nmcli connection down LRL-Home", allow_network_change=True)


@pytest.mark.parametrize("command", [
    "python -c 'c.change_to_program_mode()'",
    "python -c 'c.change_to_run_mode()'",
    "python -c 'c.program_area_write(0, b\"\")'",
    "python -c 'c.file_to_plc_program(x)'",
])
@pytest.mark.parametrize("allow", [False, True])
def test_plc_calls_always_refused(command, allow):
    with pytest.raises(pi_ssh.CommandRefused, match="PLC"):
        pi_ssh.check_command(command, allow_network_change=allow)


# --- sudo handling and redaction -------------------------------------------

def test_prepare_command_without_sudo():
    assert pi_ssh.prepare_command("hostname", PASSWORD) == ("hostname", None)


def test_prepare_command_rewrites_every_sudo():
    command, stdin = pi_ssh.prepare_command("sudo a && sudo b", PASSWORD)
    assert command == "sudo -S -p '' a && sudo -S -p '' b"
    assert stdin == (PASSWORD + "\n").encode()


def test_redact_removes_secret():
    assert pi_ssh.redact(f"pw={PASSWORD}!", PASSWORD) == "pw=***!"


def test_redact_empty_secret_is_noop():
    assert pi_ssh.redact("abc", "") == "abc"


# --- run_command with a fake channel ---------------------------------------

class FakeChannel:
    def __init__(self, out=b"", err=b"", exit_code=0, never_finishes=False):
        self._out, self._err = out, err
        self._exit_code = exit_code
        self._never_finishes = never_finishes
        self.executed = None
        self.sent = b""
        self.closed = False

    def exec_command(self, command):
        self.executed = command

    def sendall(self, data):
        self.sent += data

    def shutdown_write(self):
        pass

    def recv_ready(self):
        return bool(self._out)

    def recv(self, n):
        chunk, self._out = self._out[:n], self._out[n:]
        return chunk

    def recv_stderr_ready(self):
        return bool(self._err)

    def recv_stderr(self, n):
        chunk, self._err = self._err[:n], self._err[n:]
        return chunk

    def exit_status_ready(self):
        return not self._never_finishes

    def recv_exit_status(self):
        return self._exit_code

    def close(self):
        self.closed = True


class FakeTransport:
    def __init__(self, channel):
        self._channel = channel

    def open_session(self):
        return self._channel


class FakeClient:
    def __init__(self, channel, transport_open=True):
        self._transport = FakeTransport(channel) if transport_open else None

    def get_transport(self):
        return self._transport


def test_run_command_returns_output_and_exit_code():
    channel = FakeChannel(out=b"KILNpi\n", err=b"warn\n", exit_code=3)
    result = pi_ssh.run_command(FakeClient(channel), "hostname", PASSWORD)
    assert result == pi_ssh.CommandResult(exit_code=3, stdout="KILNpi\n", stderr="warn\n")
    assert channel.executed == "hostname"
    assert channel.sent == b""


def test_run_command_sends_password_to_sudo_and_never_returns_it():
    channel = FakeChannel(out=f"echoed {PASSWORD}\n".encode())
    result = pi_ssh.run_command(FakeClient(channel), "sudo whoami", PASSWORD)
    assert channel.executed == "sudo -S -p '' whoami"
    assert channel.sent == (PASSWORD + "\n").encode()
    assert PASSWORD not in result.stdout
    assert "***" in result.stdout


def test_run_command_times_out():
    channel = FakeChannel(never_finishes=True)
    result = pi_ssh.run_command(FakeClient(channel), "sleep 100", PASSWORD, timeout_s=0.2)
    assert result.exit_code == pi_ssh.TIMEOUT_EXIT_CODE
    assert "timed out" in result.stderr
    assert channel.closed


def test_run_command_closed_transport():
    with pytest.raises(ConnectionError):
        pi_ssh.run_command(FakeClient(FakeChannel(), transport_open=False), "hostname", PASSWORD)


def test_run_command_decodes_bad_utf8_without_crashing():
    channel = FakeChannel(out=b"ok \xff\xfe")
    result = pi_ssh.run_command(FakeClient(channel), "x", PASSWORD)
    assert result.stdout.startswith("ok ")


# --- command line ----------------------------------------------------------

def test_main_refuses_disruptive_command_before_connecting(tmp_path, capsys, monkeypatch):
    secrets = write_secrets(tmp_path, GOOD_SECRETS)

    def fail_connect(*_args, **_kwargs):
        raise AssertionError("must not connect for a refused command")

    monkeypatch.setattr(pi_ssh, "connect", fail_connect)
    code = pi_ssh.main(["--secrets", str(secrets), "run", "sudo reboot"])
    assert code == 2
    assert "refused" in capsys.readouterr().err


def test_main_reports_missing_secrets(tmp_path, capsys):
    code = pi_ssh.main(["--secrets", str(tmp_path / "nope.yaml"), "run", "hostname"])
    assert code == 2
    assert "not found" in capsys.readouterr().err


def test_main_connection_error_does_not_leak_password(tmp_path, capsys, monkeypatch):
    secrets = write_secrets(tmp_path, GOOD_SECRETS)

    def boom(*_args, **_kwargs):
        raise OSError(f"bad login using {PASSWORD}")

    monkeypatch.setattr(pi_ssh, "connect", boom)
    code = pi_ssh.main(["--secrets", str(secrets), "run", "hostname"])
    assert code == 3
    assert PASSWORD not in capsys.readouterr().err
