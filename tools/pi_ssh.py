"""Run commands on the KILNpi (Raspberry Pi CM5) over SSH from the dev machine.

Dev-machine tool only: it is never deployed to the Pi.

Usage (from the project root, with the project virtualenv active):

    python tools/pi_ssh.py run "hostname; ip -br a"
    python tools/pi_ssh.py run "sudo nmcli device status"
    python tools/pi_ssh.py --host 192.168.100.20 run "uptime"
    python tools/pi_ssh.py put local.txt /home/admin/local.txt
    python tools/pi_ssh.py get /home/admin/remote.txt remote.txt

The login comes from the git-ignored ``secrets.yaml`` (section ``cm5``); the password
is never printed. ``--host`` overrides the host name, for example to use the static
Ethernet address 192.168.100.20 instead of ``KILNpi.local``.

Safety rules (see ``check_command``):

* Commands that call the PLC stop / run-mode / program-write functions of the ``fins``
  library are always refused.
* Commands that can cut off the SSH session (network, Wi-Fi, firewall, SSH and
  password changes, reboot) are refused unless ``--allow-network-change`` is given.
  Give that flag only after the owner approved the specific change, and set a
  rollback first.

The first connection to a host pins its key in ``~/.ssh/kilnpi_known_hosts``; a
later key mismatch is a hard error.
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import paramiko
import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SECRETS_PATH = PROJECT_ROOT / "secrets.yaml"
KNOWN_HOSTS_PATH = Path.home() / ".ssh" / "kilnpi_known_hosts"

DEFAULT_TIMEOUT_S = 60
CONNECT_TIMEOUT_S = 10
POLL_INTERVAL_S = 0.05
READ_CHUNK_BYTES = 65536
TIMEOUT_EXIT_CODE = 124  # same value as the coreutils ``timeout`` command
REDACTED = "***"

# Commands naming these ``fins`` calls could stop the PLC or rewrite its program.
# Refused with no override.
PLC_FORBIDDEN_PATTERN = re.compile(
    r"change_to_program_mode|change_to_run_mode|program_area_write|file_to_plc_program"
)

# Commands that can cut off this SSH session or change how the Pi can be reached or
# powered. Allowed only with --allow-network-change.
_ETC_NETWORK_FILES = r"/etc/(NetworkManager|ssh|network|nftables\.conf|wpa_supplicant|dhcpcd)"
DISRUPTIVE_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p) for p in (
        r"\bnmcli\s+(connection|con|c)\s+(modify|mod|down|delete|add|edit|reload)\b",
        r"\bnmcli\s+(device|dev|d)\s+(disconnect|set|modify|delete)\b",
        r"\bnmcli\s+(radio|networking)\b.*\boff\b",
        r"\bip\s+(link|addr|address|route|rule)\s+(set|add|del|delete|flush|replace|change)\b",
        r"\b(ifdown|ifup|dhclient|netplan|wpa_cli)\b",
        r"\b(nft|iptables|ip6tables|ufw|firewall-cmd)\b",
        r"\bsystemctl\s+(stop|restart|disable|mask|reload|kill|try-restart)\s+\S*"
        r"(NetworkManager|ssh|sshd|wpa_supplicant|networking|dhcpcd)",
        # A redirect aimed at the file, or a writing tool whose arguments name it.
        r">\s*" + _ETC_NETWORK_FILES,
        r"\b(tee|sed\s+-i|cp|mv|rm)\b[^|;&]*" + _ETC_NETWORK_FILES,
        r"\bpasswd\b",
        r"\b(shutdown|reboot|poweroff|halt)\b",
        r"\bsystemctl\s+(reboot|poweroff|halt)\b",
    )
)

SUDO_PATTERN = re.compile(r"\bsudo\b")
SUDO_NO_PROMPT = "sudo -S -p ''"  # read the password from stdin, print no prompt


class CommandRefused(Exception):
    """Raised when a command breaks a safety rule of this tool."""


class SecretsError(Exception):
    """Raised when secrets.yaml is missing or incomplete."""


@dataclass(frozen=True)
class PiLogin:
    host: str
    user: str
    password: str


@dataclass(frozen=True)
class CommandResult:
    exit_code: int
    stdout: str
    stderr: str


def load_login(secrets_path: Path = DEFAULT_SECRETS_PATH, host: str | None = None) -> PiLogin:
    """Read the Pi login from the ``cm5`` section of secrets.yaml.

    ``host`` overrides the host in the file (for example a static IP address).
    """
    if not secrets_path.is_file():
        raise SecretsError(f"secrets file not found: {secrets_path}")
    data = yaml.safe_load(secrets_path.read_text(encoding="utf-8")) or {}
    cm5 = data.get("cm5")
    if not isinstance(cm5, dict):
        raise SecretsError("secrets file has no 'cm5' section")

    user = cm5.get("username")
    password = cm5.get("password")
    if not user or not password:
        raise SecretsError("'cm5' section needs both 'username' and 'password'")

    resolved_host = host or _host_from_ssh_field(cm5.get("ssh")) or cm5.get("hostname")
    if not resolved_host:
        raise SecretsError("no host given: pass --host or set 'ssh' or 'hostname' under 'cm5'")
    return PiLogin(host=str(resolved_host), user=str(user), password=str(password))


def _host_from_ssh_field(ssh_field: object) -> str | None:
    """Return the host part of a ``user@host`` string, or None if absent."""
    if not isinstance(ssh_field, str) or "@" not in ssh_field:
        return None
    return ssh_field.split("@", 1)[1] or None


def check_command(command: str, allow_network_change: bool = False) -> None:
    """Raise CommandRefused if the command breaks a safety rule."""
    if PLC_FORBIDDEN_PATTERN.search(command):
        raise CommandRefused(
            "refused: the command names a PLC stop / run-mode / program-write call; "
            "these must never be used from this project"
        )
    if allow_network_change:
        return
    for pattern in DISRUPTIVE_PATTERNS:
        if pattern.search(command):
            raise CommandRefused(
                "refused: this command can cut off the SSH session or change how the Pi "
                "is reached or powered. Get the owner's approval, set a rollback, then "
                "repeat with --allow-network-change"
            )


def prepare_command(command: str, password: str) -> tuple[str, bytes | None]:
    """Make ``sudo`` read its password from stdin.

    Returns the command to run and the bytes to send on stdin (None if no sudo).
    """
    if not SUDO_PATTERN.search(command):
        return command, None
    return SUDO_PATTERN.sub(SUDO_NO_PROMPT, command), (password + "\n").encode("utf-8")


def redact(text: str, secret: str) -> str:
    """Replace every occurrence of ``secret`` in ``text``."""
    return text.replace(secret, REDACTED) if secret else text


def connect(login: PiLogin, known_hosts_path: Path = KNOWN_HOSTS_PATH) -> paramiko.SSHClient:
    """Open an SSH connection, pinning the host key on first use.

    A key that differs from the pinned one raises ``paramiko.BadHostKeyException``.
    """
    known_hosts_path.parent.mkdir(parents=True, exist_ok=True)
    known_hosts_path.touch(exist_ok=True)

    client = paramiko.SSHClient()
    client.load_host_keys(str(known_hosts_path))
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())  # pin on first use
    client.connect(
        login.host,
        username=login.user,
        password=login.password,
        timeout=CONNECT_TIMEOUT_S,
        banner_timeout=CONNECT_TIMEOUT_S,
        auth_timeout=CONNECT_TIMEOUT_S,
        look_for_keys=False,
        allow_agent=False,
    )
    client.save_host_keys(str(known_hosts_path))
    return client


def run_command(
    client: paramiko.SSHClient,
    command: str,
    password: str,
    timeout_s: float = DEFAULT_TIMEOUT_S,
) -> CommandResult:
    """Run one command and return its output; exit code 124 means it timed out."""
    remote_command, stdin_bytes = prepare_command(command, password)

    transport = client.get_transport()
    if transport is None:
        raise ConnectionError("SSH transport is not open")
    channel = transport.open_session()
    channel.exec_command(remote_command)
    if stdin_bytes is not None:
        channel.sendall(stdin_bytes)
    channel.shutdown_write()

    out_chunks: list[bytes] = []
    err_chunks: list[bytes] = []
    deadline = time.monotonic() + timeout_s
    timed_out = False
    while True:
        drained = _drain(channel, out_chunks, err_chunks)
        if channel.exit_status_ready() and not drained:
            break
        if time.monotonic() >= deadline:
            timed_out = True
            break
        if not drained:
            time.sleep(POLL_INTERVAL_S)

    if timed_out:
        channel.close()
        exit_code = TIMEOUT_EXIT_CODE
        err_chunks.append(f"\n[timed out after {timeout_s:g} s]\n".encode("utf-8"))
    else:
        exit_code = channel.recv_exit_status()
        channel.close()

    stdout = redact(b"".join(out_chunks).decode("utf-8", errors="replace"), password)
    stderr = redact(b"".join(err_chunks).decode("utf-8", errors="replace"), password)
    return CommandResult(exit_code=exit_code, stdout=stdout, stderr=stderr)


def _drain(channel: paramiko.Channel, out_chunks: list[bytes], err_chunks: list[bytes]) -> bool:
    """Move any waiting stdout / stderr bytes into the lists; True if anything moved."""
    moved = False
    while channel.recv_ready():
        out_chunks.append(channel.recv(READ_CHUNK_BYTES))
        moved = True
    while channel.recv_stderr_ready():
        err_chunks.append(channel.recv_stderr(READ_CHUNK_BYTES))
        moved = True
    return moved


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run commands on the KILNpi over SSH.")
    parser.add_argument("--host", help="host or IP, overriding secrets.yaml (e.g. 192.168.100.20)")
    parser.add_argument("--secrets", type=Path, default=DEFAULT_SECRETS_PATH, help="path to secrets.yaml")
    sub = parser.add_subparsers(dest="action", required=True)

    run = sub.add_parser("run", help="run one shell command on the Pi")
    run.add_argument("command")
    run.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_S, help="seconds before giving up")
    run.add_argument("--allow-network-change", action="store_true",
                     help="allow commands that can cut off SSH (needs owner approval and a rollback)")

    put = sub.add_parser("put", help="copy a local file to the Pi")
    put.add_argument("local", type=Path)
    put.add_argument("remote")

    get = sub.add_parser("get", help="copy a file from the Pi")
    get.add_argument("remote")
    get.add_argument("local", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    try:
        login = load_login(args.secrets, args.host)
        if args.action == "run":
            check_command(args.command, args.allow_network_change)
    except (SecretsError, CommandRefused) as exc:
        print(exc, file=sys.stderr)
        return 2

    try:
        client = connect(login)
    except (OSError, paramiko.SSHException) as exc:
        print(f"could not connect to {login.host}: {redact(str(exc), login.password)}", file=sys.stderr)
        return 3

    try:
        if args.action == "run":
            result = run_command(client, args.command, login.password, args.timeout)
            sys.stdout.write(result.stdout)
            sys.stderr.write(result.stderr)
            return result.exit_code
        with client.open_sftp() as sftp:
            if args.action == "put":
                sftp.put(str(args.local), args.remote)
            else:
                sftp.get(args.remote, str(args.local))
        return 0
    except (OSError, paramiko.SSHException) as exc:
        print(f"{args.action} failed: {redact(str(exc), login.password)}", file=sys.stderr)
        return 4
    finally:
        client.close()


if __name__ == "__main__":
    sys.exit(main())
