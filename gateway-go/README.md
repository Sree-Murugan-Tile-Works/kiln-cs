# Kiln gateway (Go) — the one used on the Pi

Reads the kiln-room temperature meters over the two ADAM-4561 RS-485 converters (and two LabJacks, when reachable),
keeps the latest value per point, serves them over Modbus TCP (port 502) for DaqFactory and can push them to
VelKilnMaster. It is the old PC's gateway, ported into this repo and adapted to run on the Raspberry Pi (`KILNpi`).
It is read-only: it never writes to a meter, and it is separate from the fan control (`fan-ctrl/`).

The Python rewrite in `../gateway/` is kept as a working alternative but is **not used** (owner decision, 2026-12-19).

## Where it came from

Source: `github.com/smtwkla/VelKilnMaster`, folder `gateway/` (last change to that folder: commit `f8ac26b`). The first
commit that added `gateway-go/` holds that source **unchanged**; the commits after it show every change for the Pi
(`git log -- gateway-go`, `git diff da67daa -- gateway-go`). The prebuilt Windows `.exe` and the `dist` folder were not
copied. Original settings are kept as `config.windows-original.yaml`.

## What was changed for the Pi (and why)

- **`rtu_transport.go` (new): tolerant serial transport.** Needed, not optional. Behind the converters the RS-485 line is
  not biased or terminated, so after a good reply it sends stray `0xFF` bytes for up to a second, and now and then flips
  a byte. The stock goburrow RTU client reads a fixed number of bytes and never throws stale ones away, so one stray byte
  made every later reply look like the wrong slave (`response slave id '31' does not match request '2'`): the unmodified
  gateway read **0 of 31** east meters on the Pi, Python read 14. The new transport drains stale bytes before each
  request, picks the CRC-correct reply for the right slave and function out of whatever arrives, and reopens the port
  after an I/O error. Only functions 3 and 4 are recognised. The library still builds the frames and checks the CRC.
- **`config.go`:** `push.url` may be empty (push off; the original refused to start without a URL although the pusher
  already handled an empty one); a non-http URL is refused; the API key can come from `KILN_GATEWAY_API_KEY`; a LabJack
  can have `enabled: false` (its points keep their Modbus register places and read 0).
- **`store.go`:** `GetTempU16` clamps before converting. Go leaves float to `uint16` undefined for negative or oversized
  numbers and the result differs between x86 (the old PC) and ARM (the Pi).
- **`main.go`:** skips disabled LabJacks. **`poller.go`:** uses the tolerant transport.
- **`config.yaml`:** the Pi version: fixed `/dev/serial/by-id/...` ports (east serial IAA5912576, west IAA5912547), push
  off, LabJacks off (plant network 192.168.16.x is not reachable from the Pi), port 502, log to stdout.
- **`kiln-gateway-go.service`:** runs as user `admin` (group `dialout`), opens port 502 with only the
  `CAP_NET_BIND_SERVICE` permission (not root), restarts on failure, and `Conflicts=` with the Python service so the two
  never open the same serial ports.

Behaviour kept as in the original: a meter value above 1500 (an open thermocouple, for example 2217 or 65535) is stored
and served as it is; the register order is the east slaves, the west slaves, then the LabJack points (confirmed from
`buildPointList` in `tcpserver.go`: 73 registers); one scan of each bus every 60 s.

## Build, test, run

Needs Go 1.26 or newer (`go.mod` says 1.26.1). On the dev laptop Go 1.26.12 is unpacked in `~/sdk/go1.26.12/go` (no
installer, no admin rights; checksum-verified download from go.dev).

```
cd gateway-go
go vet ./... && go test ./...          # 34 tests: config, store, TCP server, pusher, tolerant transport
./build-pi.sh                          # kiln-gateway-linux-arm64 (for the Pi) and kiln-gateway.exe (Windows)
./kiln-gateway -config config.yaml     # run in the foreground
```

On the Pi: files in `/home/admin/kiln-gateway-go/` (`kiln-gateway`, `config.yaml`); service `kiln-gateway-go`.

```
sudo systemctl status kiln-gateway-go        journalctl -u kiln-gateway-go -f
python tools/pi_ssh.py put gateway-go/kiln-gateway-linux-arm64 kiln-gateway-go/kiln-gateway   # from the laptop
sudo systemctl restart kiln-gateway-go
```

## What the readings mean while the kiln is under work (owner, 2026-12-19)

Only the two ADAM-4561 converters and some meters are connected; the kiln is being worked on, so most of the bus is not
wired and many meters have no sensor. This is expected, not a fault:
- A meter that does not answer is simply not connected to the bus yet: its point has no value and its Modbus register
  reads 0 (the log shows it as an error for that point).
- A meter that answers with a huge number (for example 2214 or 65535 on points 31 and 61) is on the bus but has no sensor
  wired: the number is the meter's "no sensor" value, and it is served as it is.
- The points that exist today are east 1 to 14 (and 61, no sensor) and west 32, 39, 40 (and 31, no sensor).
Nothing needs fixing for this; the points fill in as the meters and sensors are wired.

## Line noise (low priority until the bus is fully wired)

The stray `0xFF` bytes and the occasional corrupted byte (a reply `03 03 09 00 98 c0 2e` instead of `03 03 02 ...`) mean
the RS-485 line floats between messages. The software now copes. The proper fix, to look at again when the kiln is back and the whole bus is wired (it is a bus-level effect, not caused by missing sensors), is at the converter: bias (pull-up
on A, pull-down on B) at one point on the bus and a 120 ohm terminator at each end, or the ADAM-4561's own termination
setting. Until then an occasional meter can still miss a scan (a corrupted reply is retried once).

## First run on the Pi (2026-12-19)

East bus: meters 1 to 14 answer (about 296, 281, 152, 181, 75, 116, 54, 44, 31, 32, 29, 31, 31, 32 deg C), 61 reads
open (no sensor); meters 15 to 30 are not connected yet. West bus: 32, 39, 40 answer, 31 reads open. A client on the laptop read the same
values over Modbus TCP port 502 and a write and an out-of-range read were refused.
