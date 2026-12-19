# ADAM-4561 on the Pi: can it collect the kiln-room temperatures?

Status: plan and test script written 2026-12-18, **not yet run on the Pi**. Owner decision (2026-12-18): the Raspberry Pi
collects the room temperatures, not the PC as before.

## 1. What is being replaced

Two Advantech **ADAM-4561** isolated USB to RS-232/422/485 converters sit on a DIN rail. Each one carries one RS-485
Modbus RTU bus of temperature meters. The old PC read them with a Go program, the *gateway*, in the private repo
`smtwkla/VelKilnMaster` (`gateway/poller.go`, `config.go`, `config.yaml`), and pushed the values to the VelKilnMaster
server. This plan covers only the serial side: can the Pi read the meters. The LabJack readers, the Modbus TCP server
and the push to the server in the Go gateway are out of scope here.

What the Go gateway does (read from the repo on 2026-12-18; these values are copied into `tools/adam4561/config.yaml`):

| Item | East bus (was COM3) | West bus (was COM4) |
|---|---|---|
| Serial | 9600 baud, 8 data bits, even parity, 1 stop bit | same |
| Modbus slaves | 1 to 30 and 61 | 31 to 60 |
| Pause between meters | 500 ms | 2000 ms |
| Override | slave 25 reads address 256 | slave 46 reads address 256 |

Every other meter: function code 3 (read holding registers), 1 register at address 128 (0x80), unsigned 16-bit,
value in deg C (scale 1.0). Timeout 500 ms, one retry. A full cycle ran every 60 s. An open thermocouple shows up as a
huge value (for example 2304); the old backend treated anything above 1500 deg C as a failed reading.

## 2. Stages and what each one proves

`tools/adam4561/scan_test.py` runs these in order and stops at the first failure (`--stage all`, the default), or one at
a time (`--stage detect|open|one|full`). It is read-only: no Modbus write is ever sent.

| Stage | Proves | Typical failure and fix |
|---|---|---|
| `detect` | The converters appear as serial ports and the configured port names exist | Nothing listed: driver or cable (section 4). Port name missing: udev rule (section 3) |
| `open` | The port opens at 9600 8E1 | Permission denied: add the user to `dialout` |
| `one` | One meter per bus answers a Modbus read | No reply: A/B swapped, wrong slave, wrong serial settings on the meter, termination |
| `full` | Every meter on the bus replies in one old-gateway cycle | Some silent: list shows which slaves; open thermocouples are flagged |

Dev-machine part (done): config check, register overrides, retry, open-thermocouple flag and the stage logic, tested
against a simulated Modbus device in `tests/tools/test_adam4561_scan_test.py`.
Hardware part (to do): all four stages against the real converters. The difference from simulation is the only thing
the Pi run adds: whether the OS driver, the udev names and the real meters behave.

## 3. Pi setup, step by step

Run these on the Pi (reach it from the laptop with `python tools/pi_ssh.py run "..."`). The first run was done on 2026-12-19 (section 6).

1. **Python packages.** In the project virtualenv on the Pi: `pip install pymodbus==3.16.3 pyserial==3.5`
   (or `pip install -r requirements.txt`).
2. **Plug in the converters and look.** `lsusb` should list two Advantech devices. `dmesg | tail -30` shows which
   kernel driver took them and which `/dev/ttyUSB*` or `/dev/ttyACM*` names they got. **Write the vendor ID, product ID
   and driver name in section 6.** I have not confirmed which USB chip the ADAM-4561 uses, so the driver is read off the
   Pi, not assumed. Raspberry Pi OS normally ships the common USB-serial drivers (`cp210x`, `ftdi_sio`, `cdc_acm`).
3. **If no `/dev/tty*` appears**, the stock kernel does not cover the chip. Then use Advantech's Linux driver for the
   ADAM-4561 from their download page, built against the Pi's kernel headers, and record the version here. Do not
   guess a driver; stop and report what `lsusb` and `dmesg` show.
4. **Serial permission.** `sudo usermod -aG dialout $USER`, then log out and in. Check with `groups`.
5. **Fixed names.** Two converters can swap `/dev/ttyUSB0` and `/dev/ttyUSB1` after a reboot. Fill in
   `tools/adam4561/99-kiln-adam.rules` using the steps in its header (vendor ID, product ID, each converter's serial
   number, or the USB port path if the serial numbers are equal), copy it to `/etc/udev/rules.d/`, reload udev, and check
   `ls -l /dev/kiln-*`. Note which physical converter is east and which is west (label them on the rail).
6. **Run the test.** From the project root on the Pi: `python tools/adam4561/scan_test.py --stage all`. Start with
   `--stage detect`, then `--stage one --bus east --slave <a meter you know is connected>`.

To check the script on the Windows laptop first (converters plugged in there): `--east-port COM3 --west-port COM4`;
Device Manager shows the real COM numbers.

## 4. If the Pi does not see the converters

Check in this order: another USB cable or port; `lsusb` shows the device (if not, it is power or cable, not a driver);
`dmesg` shows an attach message with no driver bound (driver problem, step 3); the converter's own power or DIP
switches (the ADAM-4561 has switches for the RS-232/422/485 mode: set it to **RS-485**; check the manual); the device
shows on the laptop (rules out a dead converter).

## 5. After the smoke test passes

Not started, and only after section 6 is filled in:

1. Convert the Go gateway's logic to a Python module in `fan-ctrl/` or its own process: the same polling and retries,
   values into SQLite (a new table, not `kiln_data`), run as a systemd service. Decide the storage and the dashboard
   view with the owner first.
2. Decide what happens to the push to VelKilnMaster (still needed? same endpoint?) and to the LabJack readers.
3. A simulated twin of the meter bus for the dev machine (the test's fake device is the start).
4. Fail-safe: these temperatures are logging only; a bus failure must never affect the fan control loop.

Open questions for the owner: which slave IDs are really connected today (the old list has 61 and not all may exist);
how the converters are wired to the Pi (direct USB or through a hub, and where the RS-485 termination and bias are);
whether the Pi, not the PC, now keeps the history the PC used to push to VelKilnMaster.

## 6. Results (first run on the Pi, 2026-12-19)

### Driver

No vendor driver is needed. Both ADAM-4561 converters are built on a Silicon Labs CP2103 USB-to-UART chip and the stock
Raspberry Pi OS kernel module **`cp210x`** (with `usbserial`) takes them. Each one becomes a plain serial port
(`/dev/ttyUSB0`, `/dev/ttyUSB1`); `dmesg` shows `cp210x converter detected` and `cp210x converter now attached to
ttyUSBn`. They do not describe themselves as Advantech or ADAM (product string "CP2103 USB to UART Bridge Controller"),
so the `detect` stage's ADAM-name check reports 0 converters; use the serial numbers below to tell them apart. The
Modbus RTU layer is Python: `pymodbus` 3.16.3 over `pyserial` 3.5 (9600 baud, 8E1, function code 3 reads only).

### Measured

| Item | Result |
|---|---|
| USB vendor:product ID | 10c4:ea60 (Silicon Labs CP210x UART Bridge, product string CP2103) |
| Kernel driver (from `dmesg`) | `cp210x` (stock kernel module, no extra driver) |
| Port names before the udev rule | `/dev/ttyUSB1` (east) and `/dev/ttyUSB0` (west); order depends on plug-in order |
| East / west converter serial numbers | east IAA5912576, west IAA5912547 (assignment inferred from which meters answered; owner to confirm) |
| `detect` | FAIL by design: no port describes itself as ADAM (0 of 2); both ports exist |
| `open` | PASS on both, 9600 8E1 |
| `one` (east slave, value) | not run separately; `full` covers it (slave 1 = 292 degC) |
| `one` (west slave, value) | not run separately; `full` covers it (slave 32 = 40 degC) |
| `full` east: replied / silent / above 1500 | 15 / 16 / 1 (slave 61 reads 65534) |
| `full` west: replied / silent / above 1500 | 4 / 26 / 1 (slave 31 reads 2215) |
| Differences from the old PC readings | not compared yet |

Notes: many silent meters are simply not connected yet (owner, 2026-12-19), so the long "no reply" lists are expected
for now. `pymodbus` also closes the port after several misses in a row, so a silent stretch does not prove each meter
is absent; retest single IDs with `--stage one` once more meters are wired. The Pi has no internet, so the libraries
were copied from the laptop for this run; set them up in a Pi virtualenv from a downloaded wheel or `requirements.txt`
mirror before the real service.

### Line noise found later the same day (2026-12-19)

A read-only raw capture on the east bus showed the meters answer correctly within 50 ms, but the line then sends stray
`0xFF` bytes for up to 600 ms afterwards, and once a reply had a corrupted byte count (`03 03 09 ...` instead of
`03 03 02 ...`). Context from the owner (2026-12-19): the kiln is under work, so only the two converters and some meters are connected, and silent meters and open readings are expected. The RS-485 line floats between messages; with the full bus wired it may need bias (pull-up on A, pull-down on B) at one point and a
120 ohm terminator at each end (or the converter's own termination setting). This explains why the east bus alternated
between 14 and 11 replies with the Python gateway (a corrupted reply is retried once, and a second miss loses the
meter for that scan). The Go gateway, which is the one now used, has a tolerant serial layer
(`gateway-go/rtu_transport.go`) that ignores the stray bytes; see `gateway-go/README.md`. Low priority: recheck the line when the kiln is back and the whole bus
is wired; the hardware fix (if still needed) is then done on site.

