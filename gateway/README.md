# Kiln gateway (Python) — kept, not used

> **Status (2026-12-22):** the Pi runs the **Go gateway**, now kept in VelKilnMaster `gateway/` (see `../gateway-go/README.md`). This Python rewrite is kept as a working, tested alternative (131 tests) but is not used. Its Pi unit was **removed** on 2026-12-22 and its files moved to `/home/admin/kiln-gateway.old-20261222`. **Do not** run `systemctl enable kiln-gateway` to bring it back: `kiln-gateway` is now the name of the Go service. To use this one again, install it under another unit name and stop the Go service first (both open the same serial ports). The Modbus register order east, west, LabJack that this port assumed is now **confirmed** by the Go source (`buildPointList`).

Reads the kiln-room temperature meters over the two ADAM-4561 RS-485 converters (and, when reachable, two LabJacks),
keeps the latest value per point, serves them over Modbus TCP for DaqFactory and can push them to VelKilnMaster.
It replaces the Go gateway (`smtwkla/VelKilnMaster`, `gateway/`) that ran on the old PC. **Read-only**: it never writes to
a meter, and it is separate from the fan control (`fan-ctrl/`).

```
python -m gateway --check                  # check gateway/config.yaml and exit
python -m gateway --simulate --once        # dev machine: simulated meters, print a table
python -m gateway --simulate               # dev machine: run everything on simulated hardware
python -m gateway --once                   # real hardware: read every point once, print a table
python -m gateway                          # real hardware: run until stopped (SIGINT / SIGTERM)
```

| Part | File | Go original |
|---|---|---|
| Settings | `config.py`, `config.yaml` | `config.go`, `config.yaml` |
| Latest reading per point | `store.py` | `store.go` |
| Meter read (shared with `tools/adam4561/scan_test.py`) | `rtu.py` | `poller.go` |
| One poller per RS-485 bus | `serial_poller.py` | `poller.go` |
| LabJack poller | `labjack_poller.py` | `labjack_poller.go` |
| Modbus TCP server (function 3 only) | `tcp_server.py` | `tcpserver.go` |
| Push to VelKilnMaster | `pusher.py` | `pusher.go` |
| Start / stop everything | `runner.py`, `__main__.py` | `main.go` |
| Simulated meters and LabJack | `sim.py` | (none) |

Differences from the Go gateway (decided 2026-12-19): a reading above `max_valid_c` (1500) is stored as an error
("open thermocouple") so the register is 0 and the push says `null` (Go stored the huge value); the Modbus TCP port is
1502 in the shipped config (502 needs root); LabJacks are `enabled: false` until the Pi can reach 192.168.16.x; the push
URL is empty (off) and its key comes from `KILN_GATEWAY_API_KEY`. The Modbus register order (east slaves, west slaves,
LabJack points) is the same as the Go gateway's.

## On the Pi (KILNpi)

Code in `/home/admin/kiln-gateway/gateway/`, virtualenv in `/home/admin/kiln-gateway/.venv` (pymodbus 3.16.3, pyserial 3.5,
PyYAML). The Pi has no internet: libraries were installed through a temporary proxy on the laptop. The service is
`kiln-gateway.service` (this folder), enabled at boot, logs in `journalctl -u kiln-gateway`.

Update the code: copy `gateway/` over `/home/admin/kiln-gateway/gateway/` (for example with `tools/pi_ssh.py put`), then
`sudo systemctl restart kiln-gateway`. The serial ports are the fixed `/dev/serial/by-id/...` names of the two converters
(serials IAA5912576 east, IAA5912547 west); if a converter is replaced, change them in `config.yaml`.

## First run on the Pi (2026-12-19)

East bus: meters 1 to 14 answer (298, 286, 151, 182, 74, 115, 55, 44, 32, 32, 29, 31, 32, 32 deg C), 61 reads open; the
rest are not wired yet. West bus: 32, 39, 40 answer (39, 36, 33), 31 reads open. Modbus TCP read from the laptop gave the
same values and refused a write and an out-of-range read. The east bus alternated between 14 and 11 replies from scan to
scan (meters 3, 6, 7 dropped out in some scans): not explained yet, see `TODO.md`.
