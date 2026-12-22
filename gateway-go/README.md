# Kiln gateway (Go) — moved back to VelKilnMaster

The Go room-temperature gateway is no longer kept here. Its source, tests, Pi build and Pi service now live in
**VelKilnMaster**, folder `gateway/` (`github.com/smtwkla/VelKilnMaster`). Change it there, not here: two copies drift.

## What moved, and where it is now

All the Pi work done here on 2026-12-19 was ported into VelKilnMaster `gateway/` unchanged on 2026-12-22:

| Was here (`gateway-go/`) | Now in VelKilnMaster |
|---|---|
| `rtu_transport.go` + `rtu_transport_test.go` (tolerant serial layer for the noisy RS-485 line) | `gateway/rtu_transport.go`, `gateway/rtu_transport_test.go` |
| `config.go`, `main.go`, `poller.go`, `store.go` changes and the other `*_test.go` (34 tests) | same file names in `gateway/` |
| `build-pi.sh` | `tooling/build-gateway.bat` (builds linux/arm64 and the Windows `.exe`) |
| `config.yaml` (Pi) | `gateway/dist-linux/config.yaml` |
| `kiln-gateway-go.service` | `gateway/dist-linux/kiln-gateway.service` + `install.sh` |
| this README's notes on line noise and the kiln under work | `docs/Module-DAQ.md` § Deployment — Raspberry Pi CM5 |

The history of the Pi changes stays in this repo's git log: `git log -- gateway-go` (import `da67daa`, Pi changes
`35b7bb4`, tolerant transport `b58186d`, readings notes `e989efb`).

## On the Pi (KILNpi) since 2026-12-22

- Service **`kiln-gateway`** (not `kiln-gateway-go`), installed by VelKilnMaster `gateway/dist-linux/install.sh`.
- Files in `/opt/kiln-gateway/`; runs as system user `kiln-gateway` (group `dialout`), not `admin`.
- Logs: `journalctl -u kiln-gateway -f`.
- Pushes to VelKilnMaster (`/api/ingest/temperatures`) every 60 s; the reverse proxy allows the Pi's address.
- Modbus TCP server on `127.0.0.1:1502` only (DaqFactory is no longer used).
- The old `kiln-gateway-go` unit and the Python `kiln-gateway` unit were removed; their folders are kept on the Pi as
  `/home/admin/kiln-gateway-go.old-20261222` and `/home/admin/kiln-gateway.old-20261222`.
