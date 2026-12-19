# Field Hardware Overview

> **Status (2026-11-14): the PLC, the HMI and the ACS560 STAY in service.** A Raspberry Pi 5
> Compute Module is **added** as a supervisor (flow calculation, logging, web interface,
> fallback table loader). If the Pi fails, the PLC continues from a lookup table. This
> supersedes the 2026-11-13 direction that the PLC, HMI and software would be replaced.
> The agreed architecture, fail-safe plan and execution plan are in §10; sections 2 and
> 4–6 describe how the existing system is wired and remain accurate.

This document captures the real field hardware behind `kiln-cs`, as described by the
project owner, and maps each physical device/sensor onto the existing `fan-ctrl`/`dashboard`
code. Items that are inferred rather than directly confirmed are marked **(verify)**.

## 1. Application

The system controls combustion-air / draft fan speed on a **Hoffman-type continuous kiln**,
regulating the flow of exhaust gas leaving the kiln by varying fan RPM in response to a
flow measurement taken across a non-standard venturi-type nozzle (§2.1).

## 2. Hardware Inventory (current system, stays in service — see §10)

| Component | Model | Role |
|---|---|---|
| HMI | Weintek cMT3072XH | Local operator touch panel — independent of the `dashboard/` Flask app, talks to the PLC directly |
| PLC | Omron CP2E-N30DT1-D | Field I/O concentrator; reads P1/P2/T sensors, drives the fan reference; the only thing `fan-ctrl/plc.py` talks to |
| Fan drive | ABB ACS560-01-12A6-4 | VFD that actually spins the combustion-air fan motor at the commanded RPM |
| Flow element | Non-standard venturi-type nozzle (§2.1) | The narrowed metal duct itself, no plate; the pressure drop it creates is the basis for the flow calculation in `calculation.calc_pv` |
| Pressure transmitter 1 (P1) | unspecified **(verify)** | High side connected **upstream** of the throat, on the narrowing part; low side vented to room/atmospheric pressure |
| Pressure transmitter 2 (P2) | unspecified **(verify)** | High side connected **in the throat** (position from the scan marks); low side also vented to room/atmospheric pressure |
| Temperature signal converter | Selec PID500-U-C-1 (48×48 panel unit, Pt100 in, 4–20 mA retransmission out; replaces the Novus TxRail-USB, owner 2026-12-19) — see §11.1 | Measures gas temperature at/near the nozzle with a 3-wire Pt100; feeds `T` in the flow equation. Not used for PID control. Programmed span **(verify)** |

### 2.1 The flow element

Owner, 2026-12-08: **there is no orifice plate; the narrowed metal duct itself is the restriction.** It is a
non-standard venturi-type nozzle. From `scan_studio/model/tunnel.yaml`, distances from the start of the 6 m metal duct
(1060 mm square outside, 5 mm wall):

| From to (mm) | Shape |
|---|---|
| 2860 to 3300 | square blends into a 1030 mm circle |
| 3300 to 3660 | cone down to 690 mm, about 25 degrees per side |
| 3660 to 3800 | short round throat |
| 3800 to 3920 | abrupt opening back to the square |

P1 is marked at 3177 mm and P2 at 3676 mm. No standard (ISO 5167) covers this shape, so its discharge coefficient
comes from calibration or simulation. Open: whether 690 mm is the inside or the outside diameter.

## 3. Physical Sensor Topology

The two pressure transmitters are **not** a single differential-pressure (ΔP) transmitter
straddling the nozzle. They are two separate **gauge** transmitters:

```
        room pressure (vent)              room pressure (vent)
                |                                  |
              [P1 lo]                            [P2 lo]
                |                                  |
duct  --------[P1 hi]---- narrowing duct ---[P2 hi]--------  duct
      (upstream)                            (in the throat)
```

- `P1` = upstream gauge pressure, `P2` = throat gauge pressure, both relative to room
  (atmospheric) pressure.
- This matches the code: `calculation.calc_pv` takes `p1`/`p2` as independent readings and
  uses the ratio `p2/p1`, rather than consuming a single ΔP signal.
- **Important nuance (see §7):** because both signals are *gauge*, not *absolute*,
  `p2/p1` is the ratio of two small numbers near zero (engineering range is configured as
  `±250` on each — see `config.parameters_definition`), not the ratio of two large
  near-atmospheric absolute pressures. Whether the flow formula as coded expects
  gauge or absolute pressures here is worth double-checking — see §7.

## 4. PLC ↔ Python Link (`fan-ctrl/plc.py`) — stays, becomes the Pi-to-PLC link (see §10)

- Protocol: Omron FINS over TCP (`fins.tcp.TCPFinsConnection`), driven by `config_params`:
  `plc_ip`, `plc_fins_port` (default `9600`), `dest_node_address`, `src_node_address`.
- Today this is **fully stubbed** — `connect()` opens a real FINS TCP socket, but
  `read_all()`/`write()`/`read_dm()`/`write_dm()` never use it; they return hardcoded raw
  values (`p1_raw=4500`, `p2_raw=4200`, `t_raw=3360`). Wiring these up to real DM register
  reads/writes on the CP2E-N30DT1-D is the main blocker before this runs against hardware.
- `cfg.plc_ai_error` (default `8000`) is the sentinel raw value `read_all` checks for to
  detect a sensor fault on a given analog input channel — consistent with Omron analog
  input units reporting a fixed out-of-range/burnout code rather than a normal scaled value
  **(verify this is the actual fault code your AI module/firmware uses)**.
- **(verify)** The CP2E-N30DT1-D base unit's built-in I/O is digital (`N30` = 30 I/O points,
  `DT1` = transistor/NPN outputs). Reading 3 analog sensors (P1, P2, T) and writing an
  analog or pulse speed reference likely requires an analog I/O expansion unit on the CP2E —
  confirm this is fitted/planned.

## 5. HMI Relationship to This Codebase (Weintek HMI stays, see §10)

The Weintek cMT3072XH is a separate, local operator panel that talks to the PLC directly —
it is **not** the same thing as `dashboard/web.py` (which is a remote/web view reading
`data.db`/`config.db`). Two things worth resolving before relying on both:

- If the HMI can write setpoints/commands into the same PLC memory area that the Python
  `fan-ctrl` daemon reads/writes, there's a potential conflict: the daemon currently treats
  `config.db`'s `cur_cmd` as the single source of truth for PID/MAN/OFF mode, and writes
  the computed RPM back to the PLC every scan. If the HMI can also write to the PLC
  independently, the two control paths could fight each other unless one is designated
  authoritative.
- This isn't yet a problem in code (since `plc.py` I/O is fully stubbed), but it's worth
  deciding before wiring up real reads/writes.

## 6. PLC ↔ Drive Link (Omron CP2E ↔ ABB ACS560): resolved 2026-11-14, the HMI bridges over Modbus (see §10)

Decided 2026-11-14 (§10.2, decision 12): the HMI reads the demanded RPM from the PLC and writes
it to the ACS560 over RS-485 Modbus RTU. The Pi never talks to the drive, and
`KilnPLC.write()` no longer carries a commanded RPM (§10.9).

Two points from the 2026-11-16 review are still open (`connection-diagram.md` §6.3 and §8):

- **How the speed reaches the drive today is unconfirmed on site.** Deck slide 5 draws a pulse
  train from the PLC to the drive. The CP2E has no analog output, and the drive's DI5 can be a
  frequency input (0–16 kHz). Chosen 2026-12-12: a pulse train from CIO 100.00 into DI5
  (`SPED`/`ACC`; PWM exists only on CIO 100.01). Whether the existing system already does this
  is **(verify on site)**.
- **Moving the reference to the HMI puts the HMI inside the control loop.** Keeping the
  existing signal, or a PLC serial option board with the Modbus-RTU Easy Master, would keep it
  out. To be decided before Phase 4.

## 7. Flow Formula, Variable by Variable

> **Resolved 2026-12-06 (points 1 and 2 below, and the open item in section 8):** the old LabVIEW program's logs
> (2021-07 to 2026-11, 2.7 million rows) fit the formula to 0.18 % only with the pressure ratio taken on **absolute**
> pressures (gauge + 101325 Pa), temperature in **°C + 273**, and the `* 1000` **outside** the square root. `calc_pv` now
> does exactly that (golden tests in `tests/fan_ctrl/test_calculation.py`); evidence in `project/kiln-log-data.md` §1.
> The listing and the discussion below describe the code *before* that change.

`fan-ctrl/calculation.py: calc_pv`:

```python
Q = C * A2 * sqrt(
        (2 * Z * R * T / M) * (K / (K - 1)) *
        ((P2/P1)**(2/K) - (P2/P1)**((K+1)/K)) *
        1000
    )
```

This is the standard compressible-flow-through-a-restriction equation (the same family used
for nozzle gas flow metering). Each symbol, where it comes from physically, and its
`config_params` name/default:

| Symbol | Meaning | Physical source | Config name | Default |
|---|---|---|---|---|
| `C` | Discharge coefficient of the nozzle (dimensionless, accounts for real vs. ideal flow through the opening) | Property of the duct shape; no standard value for this one, so only calibration or simulation gives it | `c` | `0.7` |
| `A2` | Effective flow area term used by this formula | Throat area | `a2` | `0.6096**2 ≈ 0.3716` |
| `Z` | Gas compressibility factor | Gas property, ~1.0 for near-ideal gas behavior | `z` | `0.981213836` |
| `R` | Universal gas constant | Physical constant, `8.31446 J/(mol·K)` | `r` | `8.31445` |
| `T` | Absolute gas temperature at the nozzle | Temperature sensor reading | `cfg.t_eng_min/max` = `0`–`250` (looks like °C, not K — see caveat below) |
| `M` | Molecular weight of the gas | Composition of the kiln exhaust gas | `m` | `89` |
| `K` | Ratio of specific heats (Cp/Cv) | Gas property; `1.4` is the ideal-diatomic-gas value (air, N₂, O₂) | `k` | `1.4` |
| `P1` | Upstream gauge pressure | Pressure transmitter 1 | scaled via `p1_eng_min/max = -250..250` |
| `P2` | Throat gauge pressure | Pressure transmitter 2 | scaled via `p2_eng_min/max = -250..250` |

All of these are editable live from the dashboard `/config` page (`config_params` table),
not hardcoded — see `fan-ctrl/config.py: parameters_definition`.

### Things worth verifying against the real instrumentation (not asserted as bugs — these
depend on calibration choices made when the constants above were derived):

1. **Gauge vs. absolute pressure.** The formula's `(P2/P1)` ratio comes from the isentropic
   flow derivation, which assumes **absolute** pressures. Both transmitters here are gauge
   (vented to atmosphere — §3), with a small engineering range (`±250`, presumably mmWC or
   a similar draft-pressure unit, not kPa-scale absolute). If `P1`/`P2` are fed into
   `calc_pv` as raw gauge values rather than `atmospheric + gauge`, the computed ratio could
   diverge substantially from the true absolute-pressure ratio the formula expects —
   especially since this is a draft/exhaust application where gauge pressure may even cross
   zero or go negative (suction). Worth confirming whether the other constants (`c`, `z`,
   etc.) were empirically tuned to compensate for this, or whether an atmospheric offset
   needs to be added before computing `p2by1`.
2. **Celsius vs. Kelvin.** The ideal-gas term `2*Z*R*T/M` assumes `T` is an **absolute**
   temperature (Kelvin). `t_eng_min/max = 0..250` strongly suggests `T` is configured in
   Celsius. If so, `T` should likely be converted to Kelvin (`+273.15`) before use, unless
   that offset has been folded into one of the other constants.
3. **Molecular weight `M = 89`.** Typical air/combustion flue gas is ~28–30 g/mol, not 89.
   This may be a deliberate site-specific value (different gas composition in this kiln's
   exhaust) or a placeholder default that hasn't been tuned yet — worth confirming against
   an actual flue-gas analysis if available.
4. **The trailing `* 1000`** inside the square root is a unit-conversion constant reconciling
   whatever units `R`, `M`, and the pressures are expressed in with the desired output units
   for `Q`. Worth tracing through once the units in points 1–3 above are confirmed, so the
   final `Q`/`q_avg` values can be labeled with a real engineering unit (currently they're
   dimensionless to the code — `kiln_data.q_value`/`q_avg` have no unit annotation anywhere).

None of this requires code changes yet — it's a calibration/verification exercise once the
real transmitters are installed and can be cross-checked against an independent flow
reading.

## 8. Raw-to-Engineering Scaling

`calculation.Scaler` linearly maps PLC raw analog-input counts to engineering units:

- `p1_plc_min/max = 0..6000` (raw counts) → `p1_eng_min/max = -250..250` (engineering units)
- Same pattern for `p2_*` and `t_*` (`t_eng_min/max = 0..250`)
- `rpm_plc_min/max` / `rpm_eng_min/max` exist in `config_params` for the same kind of
  scaling on the motor RPM read-back path, though nothing in `plc.py` uses them yet (`write()`
  is still a stub).

## 9. Open Questions / To Verify

- [ ] Exact models/ranges/output signal (4–20mA? 0–10V?) of the two pressure transmitters
  and the temperature sensor.
- [ ] Does the CP2E-N30DT1-D have (or will it get) the analog I/O expansion module(s) needed
  to read 3 analog channels and drive the fan reference?
- [ ] PLC ↔ ACS560 command path: analog reference vs. Modbus RTU vs. fieldbus module (§6).
- [ ] Whether the Weintek HMI can independently write to PLC memory the Python daemon also
  controls, and if so, which side is authoritative (§5).
- [ ] Gauge-vs-absolute pressure and Celsius-vs-Kelvin temperature assumptions in
  `calc_pv` (§7, points 1–2).
- [ ] Real-world value/justification for molecular weight `M = 89` (§7, point 3).

These are tracked as follow-up items in `TODO.md`.

> Note (2026-11-13): items in §7 describe how `calc_pv` looks against textbook engineering.
> The owner has stated the equation was empirically tuned ~20+ years ago, so these are
> *verification* points, not fixes to apply. See `project/process-description.md` §3.

## 10. Control Architecture (agreed 2026-11-14)

> **Supersedes the 2026-11-13 direction** ("a Pi, a new HMI and a new VFD replace the PLC, HMI
> and software"). The Omron PLC, the Weintek HMI and the ABB ACS560 **stay in service**. A
> Raspberry Pi 5 Compute Module is **added** as a supervisor. A shareable approval page
> exists (private until the owner shares it): https://claude.ai/artifact/QTxBwFJL4baTap6qoHf4Ba

Status labels: **decided** = agreed with the owner in the 2026-11-14 design discussion;
**proposed** = suggested, not yet agreed; **open** = needs a value or a decision.

### 10.1 Principle

The PLC and HMI are the reliable layer. The Pi is allowed to fail. The PLC cannot do a square
root (no such instruction in the CP1E/CP2E instruction reference; floating-point add,
subtract, multiply and divide exist), so the Pi does the flow calculation. If the Pi stops,
the PLC continues from a lookup table.

### 10.2 Who drives what

| Function | Owner | How | If the owner fails |
|---|---|---|---|
| Read P1, P2, duct T | PLC | CP1W-AD041 analog unit, 0–6000 counts, 8000 = open circuit (§11.3) | Fixed safe RPM and alarm (**decided**) |
| Flow calculation (square root) | Pi | Existing `calc_pv`, unchanged. Reads counts from the PLC, writes flow and a heartbeat back (**decided**) | PLC uses its lookup table (**proposed**) |
| PID loop | PLC | PLC PID with the existing constants (**decided**). Textbook Python PID is used for simulation only; whether to match the PLC's PIDAT form is decided after simulation (§12.7) | **open** |
| Speed to the drive | HMI | Reads demanded RPM from the PLC, writes it to the ACS560 over RS-485 Modbus RTU (X5), reads status back (**decided**) | Drive comms-loss action goes to a safe speed (**decided**, parameters **open**) |
| Run / stop | PLC start/stop output direct to drive input DI1; no hardwired switch (owner, 2026-12-12) | The Pi never stops the fan; a software `OFF` means "go to safe speed" (**decided**) | Independent of the Pi |
| Emergency stop | Hardwired E-stop | Drive Safe Torque Off inputs (**decided**, wiring to verify) | Independent of every computer |
| Logging, history | Pi | SQLite as today | History gap only |
| Changing settings | Pi (Flask) | Setpoint and constants entered on the web page, pushed to the PLC (mechanism **open**) | PLC keeps its last values |
| Fallback lookup table | Pi builds, PLC uses | Table of flow over (P2/P1, T) generated from `calc_pv`, loaded into PLC memory (**decided**) | PLC keeps the last loaded table |
| Operator display on the Pi | Pi | Flask dashboard in a browser over the network; the kiosk monitor on the CM5 is on hold (owner, 2026-12-12) | Weintek HMI still works |

### 10.3 Connections

```
                           Ethernet (FINS/TCP candidate, protocol open)
                  +---------------------------------------------------+
                  |                                                   |
 sensors --4-20 mA / 0-10 V--> PLC (CP2E-N30DT1-D + CP1W-AD041) <--Ethernet--> HMI (cMT3072XH)
 P1, P2, T                        192.168.100.7              192.168.100.1 (LAN2)
                                                                        |
                                                  RS-485 Modbus RTU, X5 (pins 30 A-, 29 B+, 31 DGND)
                                                                        |
 Pi (Raspberry Pi 5 CM)                                         ACS560-01-12A6-4 --> motor and fan
                                                                        ^
 PLC start/stop out --> DI1,  E-stop --> Safe Torque Off --------+
```

- Terminal-level wiring, the network plan, the drive parameters the Modbus link depends on and
  a site verification checklist are in `project/connection-diagram.md` (2026-11-16).
- The HMI's second LAN port (LAN 1, 192.168.16.19) is on the plant network. **Decided
  2026-12-03:** the Pi gets two Ethernet ports. Port 2 joins the control network (PLC, HMI
  LAN2, 192.168.100.x) and port 1 joins the company LAN, so the Pi is reachable from the
  company and is the only gateway; the PLC stays off the company LAN. The two other ideas
  (PLC behind the HMI, VLANs on one switch) and the reasons are in
  `project/network-and-control-decisions.md` D1. The CP2E-N30's two Ethernet ports are a
  built-in switch (W613), so the Pi can plug into PORT B; the PLC allows 3 user FINS/TCP
  connections plus 1 for CX-Programmer (W614).
- The drive has one Modbus master (the HMI). The Pi never talks to the drive.
- Sensors stay wired to the PLC. The Pi needs no ADC and no RS-485; its carrier board only
  needs Ethernet (§11.5).

### 10.4 Normal operation, one scan

1. The PLC reads P1, P2 and duct temperature.
2. The Pi reads those counts from the PLC.
3. The Pi calculates flow (`calc_pv`).
4. The Pi writes the flow and an incrementing heartbeat to the PLC.
5. The PLC's PID runs on that flow against the setpoint and stores the demanded RPM.
6. The HMI reads the demanded RPM and writes it to the drive over Modbus.
7. The drive reports status to the HMI, which passes it to the PLC.
8. The Pi logs readings, flow, RPM and drive status.

While healthy the Pi is inside this loop. That is the reason for the heartbeat and the table.

### 10.5 Fail-safe plan

| What fails | Detection | What happens | Status |
|---|---|---|---|
| Pi stops, crashes or loses the network | Heartbeat does not change for longer than a timeout | PLC switches flow source to the lookup table over (P2/P1, T), PID keeps running. Returns to the Pi after several consecutive good heartbeats to avoid flapping | **proposed**; timeouts **open** |
| A sensor fails (P1, P2, T) | AD041 returns 8000 (loop under 3.2 mA) or value outside its valid band | PLC leaves the PID and sets a fixed safe RPM; alarm on HMI and web page | **decided**; safe RPM **open** |
| HMI fails or the RS-485 link breaks | Drive notices Modbus messages stopped | Drive goes to its configured safe speed by its own comms-loss setting | **decided**; values **open**. Needs 58.14 = Speed ref safe (the default, Fault, trips the drive), 28.41 = safe frequency, 58.16 timeout; the HMI must keep rewriting the reference because reads do not reset the timer with the default 58.15 (`connection-diagram.md` §5.2) |
| PLC fails | HMI sees demanded RPM stop updating | Not decided. Option: HMI writes the safe speed when the PLC value goes stale | **open** |
| Drive fault | Fault relay (RO3) and Modbus status | Drive trips by its own protection; alarm; restart rules to be written | **open** |
| Lookup table unusable (ratio outside the table, or not loaded) | PLC range check before interpolating | Same as a sensor failure: fixed safe RPM and alarm | **proposed** |
| Power cut or restart | Normal power-up | PLC and HMI resume; the Pi boots and re-syncs; the PLC start/stop output decides whether the drive runs; the Pi cannot start or stop the fan | restart rules **open** |
| Emergency stop | Operator presses E-stop | Drive removes torque through Safe Torque Off, no software involved | hardware exists, wiring to verify |

Hard rules:

- The Pi can fail without stopping or changing the fan beyond the table behaviour.
- The Pi never stops the fan.
- One control path per signal: no second device writes to the drive.
- Safety functions (E-stop, STO) are hardwired. Start/stop is the PLC output, with no hardwired switch (owner, 2026-12-12).
- Dev machine first, hardware last (`CLAUDE-COMMON.md` Deployment Model).

### 10.6 Fallback lookup table (**decided**, details **open**)

> **Note 2026-12-06:** `calc_pv` now takes the ratio of absolute pressures, so `r` is about 0.9995 (for example
> (101325 + 87) / (101325 + 119)), not 0.73. The table's `r` axis (or the single `h(r)` table) needs fine resolution
> very close to 1, or better a table over the drop `P1 - P2` and `T`. Decide this when the table is built.
>
> **2026-12-08:** backup values for the table over `P1 - P2` and `T` are in §10.6.1 (**proposed**).
> The text about `r = P2/P1` below is kept as history.

The flow in `calc_pv` is, apart from fixed constants, a function of only the pressure ratio
`r = P2/P1` and temperature `T`. The PLC can compute `r` (it has float divide). So the Pi
evaluates `calc_pv` ahead of time over a grid of (`r`, `T`) and loads the result into PLC
memory; the PLC interpolates. This gives the PID nearly the same flow value without the
square root and without the Pi.

**Simpler form found 2026-11-16 (proposed, replaces the 2-D grid if agreed):** `T` is a plain
multiplier inside the square root, so `Q = g(T) × h(r)` exactly. Two 1-D tables and one
floating-point multiply give the same result as a 2-D table. The CP2E has `APR(069)` for 1-D
line-segment tables with floating-point data (W483); outside the table it holds the end value
instead of extrapolating. DM is kept in non-volatile RAM without a battery (W614), so a loaded
table survives a power cut.

Open points: table spacing and range, scaling of the flow value into the PID's input word
(PIDAT takes an unsigned binary word; the PLC also has floating-point math), behaviour at the
table ends, the step in PID input when switching between the Pi's averaged flow and the
unaveraged table flow, the sign convention of P1/P2 under suction (a ratio above 1 is outside
the formula's domain), and regeneration when the `calc_pv` constants are edited on the
dashboard. The table must be
built from the unchanged `calc_pv`; its constants stay frozen (§CLAUDE.md Key Conventions).

#### 10.6.1 Table over P1 − P2: backup values (2026-12-08, **proposed**)

**Data basis.** LabVIEW logs (`kiln-log-data.md`), 2021-07 to 2026-11, kiln running only, 10-minute
medians so that momentary readings drop out.

| Signal | Median | 90 % of the time | 99 % of the time |
|---|---|---|---|
| P1 (Pa gauge) | 131 | 115 to 157 | 108 to 179 |
| P2 (Pa gauge) | 104 | 86 to 129 | 76 to 148 |
| P1 − P2 (Pa) | 26 | 19 to 44 | 17 to 51 |
| T (°C) | 138 | 122 to 152 | 113 to 165 |
| Q (legacy value) | 36 | 31 to 47 | 29 to 51 |

P1 − P2 was higher in 2026 (median 39 Pa, 99.5th percentile 58 Pa) than in earlier years. T was above
170 °C for about 160 hours, mostly in December 2025. The table covers **P1 − P2 = 10 to 70 Pa** and
**T = 80 to 260 °C**, which holds 99.9 % of running minutes.

**Tables** (16 points), with `Q = H(P1 − P2) × G(T)`:

| P1 − P2 (Pa) | 10 | 12.5 | 15 | 17.5 | 20 | 25 | 30 | 35 | 40 | 50 | 60 | 70 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| H | 22.47 | 25.12 | 27.52 | 29.73 | 31.78 | 35.53 | 38.92 | 42.04 | 44.94 | 50.24 | 55.03 | 59.44 |

| T (°C) | 80 | 140 | 200 | 260 |
|---|---|---|---|---|
| G | 0.9245 | 1.0000 | 1.0702 | 1.1360 |

Example: 30 Pa at 200 °C gives 38.92 × 1.0702 = 41.65.

**Regenerating them.** H is the flow formula at T = 140 °C and P1 = 131 Pa gauge, with
P2 = 131 − (P1 − P2), using the `calc_pv` constants as the old system had them (`Z` = 0.98128836;
`config.py` differs by 0.008 %). G = `sqrt((T + 273) / 413)`. Holding P1 at 131 Pa costs almost
nothing, because the 101325 Pa added to it dominates. Regenerate H if a flow constant is changed.

**Algorithm** (piecewise linear interpolation, each PLC scan):

1. Convert the counts to P1, P2 (Pa) and T (°C).
2. On a sensor fault or a negative `P1 − P2`, use the safe RPM and raise an alarm (§10.5).
3. Average P1 and P2, then `dP = P1 − P2`.
4. Interpolate H between the two points around `dP`:
   `H = H0 + (dP − dP0) × (H1 − H0) / (dP1 − dP0)`.
5. Interpolate G from T the same way.
6. `Q = H × G`, passed to the PID.

Steps 4 and 5 are one `APR(069)` each, followed by one floating-point multiply. No square root is
needed. Outside the table `APR` holds the end value.

**Accuracy**, replaying the logged minutes that fall inside the table:

| Compared with | Median error | 99 % of minutes within | Worst |
|---|---|---|---|
| Flow formula | 0.09 % | 0.20 % | 0.25 % |
| Old system's logged Q | 0.21 % | 0.45 % | rare large outliers |

The formula itself differs from the logged Q by 0.12 % (median), and by more than 5 % on 0.017 % of
minutes. These figures are **calculation accuracy only**. Sensor error and noise come on top: 0.5 Pa
at a 26 Pa difference moves Q by about 1 %.

**Still to check:** both pressure transmitters are 0 to 250 Pa (count scaling); the `APR(069)` table
layout and floating-point settings (W483); the safe RPM value and how far outside the table counts as
a fault; temperatures above 260 °C (about 330 °C was logged before the November 2026 stop, where the
held end value reads Q several percent low).

### 10.7 Decisions log (2026-11-14)

| # | Decision | Status |
|---|---|---|
| 1 | ACS560-01-12A6-4 stays (an earlier "replace the VFD" answer was a misclick) | decided |
| 2 | Drive link is hybrid: Modbus RTU for speed and status, hardwired start/stop and STO | decided |
| 3 | Weintek HMI's RS-485 link to the drive carries status only today | decided (owner statement) |
| 4 | Flask dashboard in a browser over the network; kiosk monitor on hold (2026-12-12); cMT stays as the PLC/drive panel | decided |
| 5 | Sensors stay on the PLC; no ADC on the Pi (earlier "4–20 mA ADC on the Pi" is dropped) | decided |
| 6 | Fixed safe speed on comms loss | decided |
| 7 | Parallel logging phase first, then Pi writes into the PLC | decided |
| 8 | PID stays in the PLC; simulate first with the textbook PID, then decide about the PLC's PIDAT form | decided |
| 9 | The Pi never stops the fan | decided |
| 10 | Carrier board chosen from a requirements list | decided, simpler now (§11.5) |
| 11 | Pi calculates `calc_pv` and writes flow plus heartbeat to the PLC | decided |
| 12 | HMI bridges the demanded RPM to the drive over Modbus | decided |
| 13 | PLC fallback is a 2-D flow table over (P2/P1, T) | decided |
| 14 | Network (2026-12-03): Pi reachable from the company LAN and the only gateway (two Ethernet ports); PLC on a physically separate control network with no route to the company LAN | decided (`network-and-control-decisions.md` D1) |
| 15 | PID moves back to the Pi; on Pi failure the PLC takes over the PID, running on the lookup-table flow (owner, 2026-12-09). Supersedes decision 8, and decision 11 for control (the Pi's flow write is kept for display and cross-check) | decided (`network-and-control-decisions.md` D2.7, memory map in `project/plc-memory-map.md`) |
| 15a | Earlier fallback order (2026-12-03): manual RPM on the HMI first, lookup table second | superseded by 15 on 2026-12-09; Pi robustness ideas remain in `project/pi-robustness-plan.md` |
| 16 | Sensors move to the process; all four loops 4-20 mA, shielded twisted pair (2026-12-02); the temperature loop is now the Selec PID500-U-C-1 active 4-20 mA output, no TxRail (2026-12-19) | decided (`connection-diagram.md` §3.6) |

### 10.8 Execution plan (each phase has a gate)

| Phase | Where | Work | Gate |
|---|---|---|---|
| 0 Collect | Site and files | PLC project (CX-Programmer), HMI project, ACS560 parameter backup, how speed leaves the PLC today | Wiring and constants written into these docs |
| 1 Simulate | Dev machine | Simulated PLC link and drive; golden tests for `calc_pv`; table generator and interpolation tests; PID simulation; failure drills (stale heartbeat, bad sensor, lost drive link) | Tests pass; PID form decided |
| 2 Log only | Site, read only | Pi reads PLC counts, calculates and logs flow; PLC controls as today; compare | Agreement within a tolerance the team sets |
| 3 Pi feeds PLC | Site, PLC change | PLC program: flow source selector, heartbeat watch, table lookup, safe-RPM handling; fan on manual or safe speed first; drill: unplug the Pi | Pi-related drills pass |
| 4 HMI drive bridge | Site, drive link | Drive comms-loss action and safe speed set; HMI writes RPM and reads status; drill: disconnect RS-485 | Drive-link drills pass; one Modbus master only |
| 5 Run and handover | Site | Run with documented manual fallback; operator notes; update these docs | Agreed run period without unexplained events |

What can be verified on the dev machine (Phase 1) versus what needs hardware (Phases 2–5)
must be stated in every change proposal (`CLAUDE-COMMON.md`).

### 10.9 Software consequences (**proposed**, nothing implemented yet)

- `fan-ctrl/plc.py` stays as the Pi-to-PLC link (real FINS reads and writes, as already
  planned in `project/implementation-plan.md`), with a simulated twin for the dev machine.
  Its write path changes: instead of writing a commanded RPM it writes the flow and the
  heartbeat, and it reads the counts, the PLC's demanded RPM and status for logging.
- The Pi-side PID (`pid.py`, `fan_drive.py`) is used in simulation. In normal operation the
  PLC runs the loop.
- New: a table generator (from `calc_pv`), a heartbeat writer, and failure-drill tests.
- Hardware addresses and FINS settings go in configuration, not in driver code.
- **Decision 15 (PID on the Pi, confirmed 2026-12-09):** sections 10.4 to 10.6 above still
  describe the earlier PLC-PID design and are superseded where they differ. The Pi runs the
  PID; the PLC PID with the table flow is the fallback. See `project/plc-memory-map.md`. The
  Pi-side PID is no longer simulation-only.
  `plc.py` writes the demanded RPM and the heartbeat; the PLC passes the RPM on and switches
  to the fallback on a stale heartbeat. The heartbeat must be incremented only after a full
  successful PID pass. Details and options in `project/network-and-control-decisions.md` D2.
- **Network (decision 14):** the Pi needs firewall rules, a login on every dashboard page and
  key-only SSH before it joins the company LAN (`network-and-control-decisions.md` D1.7).

### 10.10 Open questions

- [ ] Safe RPM value; heartbeat and comms-loss timeouts.
- [ ] Behaviour if the PLC itself fails.
- [ ] Pi-to-PLC protocol (FINS/TCP is the candidate). The memory map is drafted in `project/plc-memory-map.md` (2026-12-09); real D addresses wait for the PLC project.
- [ ] ACS560 comms-loss values (safe frequency, timeout). The parameters and the default register map are now known (`connection-diagram.md` §5.2); the installed drive's settings are not.
- [ ] How the speed leaves the PLC today, and exactly what the HMI writes to the drive today.
- [ ] PLC PID constants and form (PIDAT, §12.7).
- [ ] Flow word scaling and table grid.
- [x] Ambient temperature sensor use: dropped, no ambient sensor input (owner, 2026-12-12).
- [x] Which network the Pi joins: both, as gateway, decided 2026-12-03 (decision 14).
- [ ] Network separation details: second Ethernet port on the Pi, company-side address, whether the HMI's LAN1 stays on the company LAN, PLC maintenance route, company IT rules, dashboard login/HTTPS and remote-write policy, PLC program password and RUN mode (`network-and-control-decisions.md` questions Q3, Q5, Q6, Q-N1 to Q-N6).
- [ ] PID on the Pi (decision 15): confirmation, fallback behaviour (hold last / safe RPM / manual on HMI / lookup table), attended or unattended kiln, RPM path, fate of the PLC PID (`network-and-control-decisions.md` Q-P0 to Q-P5).
- [ ] Restart rules after a power cut.
- [ ] Drive fault handling and restart.

## 11. Instrument and Control-Unit Data (from vendor documents)

Added 2026-11-14 from the owner's Google Drive folder of vendor manuals. Copies of the files
that could be fetched are in `project/reference-docs/` (see §11.6). Facts below are quoted
from those documents; anything marked **(verify)** is inference. Sections 11.1–11.4 describe
parts that **stay in service**; they matter for the PLC program and for understanding the
existing scaling.

**Probe panel (owner, 2026-12-12).** The Selec PID500-U-C-1 with its Pt100 and the two pressure transmitters sit in a separate probe panel near the duct, joined to the control panel by one 80 ft armoured cable with 4 twisted pairs (3 loops, 1 spare). See `connection-diagram.md` §3.7 and `sensor-wiring.svg`.

### 11.1 Temperature signal converter: Selec PID500-U-C-1 (owner, 2026-12-19)

The Novus TxRail-USB is no longer used. A Selec PID500-U-C-1 reads the 3-wire Pt100 and retransmits
the temperature as 4–20 mA to the PLC. It is used only as a converter, not for PID control.
Source: `docs/PID500-U_Operating_Manual.pdf` (page numbers are the manual's own).

| Item | Value |
|---|---|
| Mounting / power | 48×48 mm panel instrument, IP65 front, 0…50 °C ambient; supply **90–270 V AC/DC, 5 VA** (terminals 1 = L, 2 = N); not loop powered |
| Input | RTD Pt100 (also thermocouples J K T R S C E B N L U W, 0–10 V, 0–20 mA); 3-wire Pt100 on terminals 14 (RTD1), 13 (RTD2), 12 (RTD3); input DIP switch plus Level 0 input type |
| Output used | Current output **0/4–20 mA, active**, terminals 8 (+) and 9 (−), max load 500 Ω, update 100 ms; set as analog retransmission (main output = Relay 2, Level 4) |
| Retransmission scaling | `A-LO` / `A-HI` (Level 2): temperature at 4 mA and 20 mA |
| Sensor failure | `S.ERR`: output level on sensor failure (High gives 20 mA); no downscale/upscale beyond that **(verify Low)** |
| Accuracy | RTD: 0.1 % of full scale ± 1 °C; sampling 200 ms; filter 1–99 s |
| Isolation | 2000 V between the supply and all inputs and outputs; input-to-output isolation not stated **(verify)** |
| Other | RS-485 Modbus RTU on 10/11 (not used), three relays (not used), 8 programmes × 16 steps (not used) |

Design implications:

- **A failed Pt100 does not produce the `8000` code.** The output goes to the `S.ERR` level (about
  6000 counts if High), a plausible value; set `A-HI` above the highest real temperature and add
  a count-band check. Loss of the PID500's mains gives 0 mA (below 3.2 mA), which does read as
  `8000`. Detail in `connection-diagram.md` §8 item 1.
- On 4–20 mA the AD041 has real wire-break detection (§12.2 is wrong on this).
- The PID500 needs a mains feed in the probe panel, unlike the loop-powered pressure transmitters.
- Terminal numbers 8/9 come from the drawings; the manual's text mentions "terminals 4 and 5" for the
  analog output, which conflicts. Confirm on the unit.

*The Novus TxRail-USB notes that stood here (inputs, 4–20 mA / 0–10 V output, USB configuration, no
isolation) are obsolete; the TxRail manual stays in `reference-docs/` for history.*

From the owner's deck (§12.1): the sensor is an **RTD (Pt100 or Pt1000) wired 3-wire** to
terminals 1, 3 and 4, and the wiring drawing shows the **0–10 V output** variant (output on
terminals 5/6 and 7/8, supply 12–30 V). If that is how it is actually wired, the temperature
reaches the PLC as 0–10 V on an AD041 voltage input, not as 4–20 mA **(verify on site)**.

Design implications (rewritten 2026-11-16; the earlier text assumed an ADC on the Pi, which
§10 dropped):

- **A failed transmitter does not produce the `8000` code.** Upscale failure (above 20.5 mA,
  the factory default) converts to about 6190 counts and downscale (below 3.8 mA) to about −75
  counts; `8000` appears only below 3.2 mA (§11.3). Fault detection in the PLC needs count-band
  checks in addition to the `8000` test, matched to the configured failure direction.
- On the **0–10 V** output a failure gives 0 V or 10 V, which are valid readings, and the
  AD041 has no open-circuit detection on that range (§12.2). Using the 4–20 mA output gives
  real wire-break detection.

### 11.2 Pressure transmitters (P1, P2)

Not in the vendor folder. **Update 2026-12-02 (owner):** the transmitter is a GEMS
5266250LBHT1C, range ±250 Pa, 24 V DC excitation, 4–20 mA output. This matches the legacy
scaling (`p1_plc_min/max = 0..6000` raw, `-250..250` engineering): 4 mA = −250 Pa = 0 counts,
20 mA = +250 Pa = 6000 counts, so zero pressure would sit at 12 mA = 3000 counts **(verify
against the datasheet, which is not in `project/reference-docs/`)**. Whether it is a 2-wire
loop, its minimum supply voltage and its fault current are still unknown. (No ADC is needed
on the Pi, §10.)

**Relocation (owner, 2026-12-02):** the two pressure transmitters and the RTD move from the
control unit to the process. The temperature loop is 4–20 mA from the Selec PID500-U-C-1 (the TxRail is no longer used, 2026-12-19) and all three
sensor loops (P1, P2, T) are 4–20 mA, one shielded twisted pair each, shield
grounded at the panel end only. Wiring, cable specification, loop-voltage check and the coupled
settings (PID500 retransmission, wiring, AD041 range code) are in
`project/connection-diagram.md` §3.4–§3.6.

### 11.3 Legacy PLC analog I/O (Omron CP1W expansion units, CP2E base)

| Unit | Specification |
|---|---|
| CP1W-AD041 (analog input) | 4 inputs. Voltage 0–5, 1–5, 0–10, ±10 V (input impedance ≥ 1 MΩ) or current 0–20 / 4–20 mA (about 250 Ω). Resolution 1/6000. Data 0000–1770 hex (**0–6000**). Accuracy 0.3 % FS (voltage) / 0.4 % FS (current) at 25 °C, doubling over 0–55 °C. Conversion 2 ms/point (8 ms for all 4). Averaging and open-circuit detection supported. Photocoupler isolation from the PLC, none between channels |
| CP1W-DA041 (analog output) | 4 outputs. 1–5, 0–10, ±10 V (load ≥ 2 kΩ) or 0–20 / 4–20 mA (load ≤ 350 Ω). Resolution 1/6000, 0–6000 counts. Accuracy 0.4 % FS at 25 °C. 2 ms/point |
| CP1W-MAD11, CP1W-TS001/101/002/102 | Mixed analog I/O and temperature (RTD/thermocouple) units listed in the same manual. Not read in detail |
| Expansion limit | Up to 3 expansion units on a 30/40/60-point CPU. Confirmed for the CP2E-N30 in W613 (2026-11-16). Expansion words follow the CPU's: inputs from CIO 2, outputs from CIO 102 (W614) |

- The full-scale value of **6000 counts** confirms the `*_plc_min/max = 0..6000` defaults. The
  Pi reads these counts from the PLC, and the golden-test data from the old system is in them.
- After power-up the unit reports `0000` for two scans plus about 50 ms, and converts nothing
  until the range codes have been written.
- **Confirmed (owner's deck, §12.2):** with open-circuit detection active, the converted data
  becomes **8000** (4–20 mA input below 3.2 mA). This is the origin of `plc_ai_error = 8000`.
- **Negative counts are legitimate.** The AD041 converts −300 to 6300 (hex FED4 to 189C).
  A 4–20 mA signal between 3.2 and 4 mA gives −300…0 as a two's-complement 16-bit value; a
  0–10 V input gives negative counts down to −0.5 V. So the old `# todo: detect and handle
  negative values` in `plc.py` is about two's complement, not an error: values above 0x7FFF
  must be sign-converted, then 8000 treated as the fault code.
- Range selection and averaging are set per input in output words n+1 and n+2: range code 00 =
  −10…10 V, 01 = 0…10 V, 10 = 1…5 V or 4…20 mA, 11 = 0…5 V or 0…20 mA, plus averaging and
  input-use bits. Which range each channel uses is unknown **(verify in the PLC program)**.
- Which expansion unit is actually fitted is still unknown. The deck's AD041 pages suggest
  the CP1W-AD041 is the unit in use.
- Other units in the same manual: CP1W-MAD11 (2 analog in + 1 analog out, 1/6000, out load
  600 Ω max for current), CP1W-TS101/TS102 (Pt100/JPt100, ±0.5 % or ±1 °C, 250 ms
  conversion), CP1W-TS001/TS002 (thermocouples K/J).

### 11.4 Legacy drive and HMI

**ABB ACS560 (firmware and hardware manuals now in `reference-docs/`; searched 2026-11-16 for
the facts below, not read cover to cover)**

- The ACS560-01-12A6-4 is frame **R1** (12.6 A, 5.5 kW).
- Built-in **Modbus RTU (EIA-485)** on terminal block X5: B+ (29), A− (30), DGND (31). Frames
  R0–R2, so this drive, have **one** combined switch `S100 TERM & BIAS` (default off); the
  separate S100 termination and S200 bias switches are on frames R3–R8.
- Embedded fieldbus, group 58: 58.01 enables Modbus RTU, 58.03 node address, 58.04/58.05 baud
  and parity, **58.14 communication loss action (default Fault, i.e. the drive trips)**, 58.15
  loss mode (default: only control-word or reference writes reset the timer), 58.16 loss time
  (default 3.0 s). Safe reference is 28.41 (frequency) or 22.41 (speed). Default registers:
  400001 control word, 400002 reference 1, 400004 status word. Details in
  `connection-diagram.md` §5.2.
- DI5 can be configured as a frequency input (0–16 kHz, group 11).
- The STO terminal numbers differ between the default-connection table (deck slide 7) and the
  hardware manual's technical data; read the labels on the drive.
- Two external control locations (EXT1/EXT2); start/stop and reference can come from I/O or
  fieldbus. Parameter 49.05 sets the reaction to a panel/PC-tool comms break (not to fieldbus).
- Hardwired **Safe Torque Off** on X4; three relay outputs (Ready, Running, Fault); two
  analog inputs (AI1 voltage or current, AI2 current at 100 Ω); 24 V auxiliary output
  (max 250 mA); 24 V AC/DC control-unit supply input on R6–R8 frames only.
- Has built-in **external PID** (group 71), usable as a drive-side fallback loop **(verify)**.

**Weintek cMT3072XH2 HMI**

- 7" 1024×600, 24 V DC (±20 %, 820 mA), IP66 front, 0–55 °C, 2× Ethernet, RS-485 (COM2/COM3),
  RS-232, CAN, USB host. EasyBuilder Pro V6.07.01 or later.
- Talked to the PLC via Omron FINS/TCP, port 9600, PLC station 0, tags imported from CX-Programmer
  `.cxr` exports. Addresses used are DM/CIO/W/H/A/T/C areas.
- Its operating range (0–55 °C) and 24 V supply are relevant if the same enclosure is reused.

### 11.5 New control unit: Raspberry Pi 5 Compute Module

Not from the vendor folder; general knowledge, to be verified against the chosen carrier board.
Under the architecture in §10 the Pi is a supervisor on the PLC's Ethernet network, so its
requirements are small.

- The CM5 module itself has no analog inputs and no RS-485. **Neither is needed**: sensors stay
  on the PLC and the Pi never talks to the drive.
- Carrier board requirements: Ethernet, 24 V DC input (or a clean 5 V supply from the cabinet),
  RTC with battery, hardware watchdog, DIN-rail mounting, industrial temperature range for the
  kiln room, eMMC or NVMe (SQLite WAL logging wears SD cards), and a display output (optional;
  the kiosk monitor is on hold).
- Choose the carrier from this list; buy once a board meets it. All Python code is
  hardware-independent and is built against simulated drivers first.
- The Pi reads and writes PLC memory over FINS (the `fins` package already in `requirements.txt`).
  Checked 2026-11-16 against the installed `fins` 1.0.5: the calls are `memory_area_read` and
  `memory_area_write`; the library negotiates FINS node addresses itself, leaves the socket
  without a timeout after connecting, and also exposes calls that stop the PLC or write its
  program, which the Pi code must never use (`connection-diagram.md` §8).
- How to flash the CM5's built-in storage (eMMC) from the Windows dev machine: §11.5.1.

#### 11.5.1 Flashing the CM5's built-in storage from Windows (2026-12-02)

**Status (2026-12-02, end of session):** the owner ran Imager and believes the flash finished;
**not yet verified.** Checked from the laptop with only USB-C connected: the `mmcblk0` disk is gone
(normal, Imager ejects it), no Raspberry Pi/Broadcom USB device is present (so J2 is probably off
and the board booted, or it is unpowered), and `KILNpi.local` does not resolve or answer ping.
This is expected: a running Raspberry Pi OS uses the IO board's USB-C only for power, so the OS
cannot be checked over that cable. See "Verifying the flash" below for how to continue.

Setup used:

- CM5 on the Raspberry Pi CM5 IO board, connected to the laptop by USB-C. The **J2 jumper is
  fitted**, which stops the CM5 booting from its storage and puts it in USB flashing mode.
- `rpiboot` and its CM5 files are installed in `C:\Program Files (x86)\Raspberry Pi\`
  (the `mass-storage-gadget64` folder makes the CM5's storage appear as a USB drive).
- Raspberry Pi Imager is installed at `C:\Program Files\Raspberry Pi Ltd\Imager\rpi-imager.exe`.

Making the storage show up on the laptop (it disappears whenever the board loses power):

1. In PowerShell:
   `& 'C:\Program Files (x86)\Raspberry Pi\rpiboot.exe' -d 'C:\Program Files (x86)\Raspberry Pi\mass-storage-gadget64'`
2. With rpiboot running, unplug the USB-C cable, wait 5 seconds and plug it back in **directly
   into the laptop** (no hub). The first two attempts stuck halfway without this replug.
3. Wait about 30 seconds. The storage appears as **`mmcblk0`, 29.1 GB** (Disk 1 on the dev laptop;
   Disk 0 is the laptop's own 1 TB Samsung NVMe, which must never be chosen). Cancel any Windows
   "format disk" prompt.

The old OS already on the storage does **not** block reflashing; Imager writes over the whole disk.

Imager settings:

- Device: Raspberry Pi 5 (covers the CM5).
- OS: Raspberry Pi OS (64-bit), the version **with desktop**, kept in case a local screen is added later (kiosk monitor on hold).
- Storage: `mmcblk0`, 29.1 GB.
- OS customisation: hostname **`KILNpi`**, username **`admin`**, password in the git-ignored
  `secrets.yaml` at the project root, never in a tracked file (**change it to a strong one before
  the Pi joins the site network**, and update `secrets.yaml`),
  timezone and keyboard layout, **SSH enabled**. Wi-Fi only if needed; the plan is wired Ethernet
  on the PLC network (§10.10).

After writing:

1. Cancel any Windows "format disk" prompt and unplug the USB-C cable.
2. **Remove the J2 jumper**, otherwise the board starts in flashing mode again.
3. Power the IO board from its normal supply with a monitor and keyboard attached and check it
   boots to the desktop.
4. Next: check SSH access (`ssh admin@KILNpi.local`), then set up the `kiln-cs` virtualenv.

Verifying the flash (pending; open questions for the owner: is J2 removed? is a monitor attached
and what does it show?). Three ways, first one preferred:

1. **Ethernet + SSH.** Plug the IO board's Ethernet into the same router/switch as the laptop,
   wait 1–2 minutes (first boot applies the settings and expands the storage), then
   `ssh admin@KILNpi.local` (login in `secrets.yaml`). Windows has no non-interactive password
   SSH, so the owner types the password once, or runs commands with `! ssh admin@KILNpi.local "<cmd>"`.
   Checks to run:
   - `cat /etc/os-release; uname -a; getconf LONG_BIT` → Raspberry Pi OS, 64-bit, desktop image
   - `hostname; id` → `KILNpi`, user `admin`
   - `lsblk; df -h /` → root on `mmcblk0`, expanded to about 29 GB
   - `systemctl is-active ssh; timedatectl` → SSH active, correct timezone
   - `python3 --version` → 3.10 or newer (kiln-cs needs it)
   - `systemctl --failed; journalctl -b -p err` → no boot errors
   - `cat /proc/device-tree/model` → Compute Module 5
2. **Monitor + keyboard:** confirm it reaches the desktop and `admin` can log in (proves boot only).
3. **Fit J2 again + rpiboot:** read the FAT boot partition from the laptop to check the image and
   the customisation (hostname, user, SSH). Proves the write, not the boot; remove J2 afterwards.

### 11.6 Reference documents

Stored in `project/reference-docs/` (fetched 2026-11-14 from the owner's Drive folder):

| File | Content |
|---|---|
| `manual_txrail_usb_transmitter_4-20ma_v20x_g_en.pdf` | Novus TxRail-USB user manual (no longer used, 2026-12-19) |
| `docs/PID500-U_Operating_Manual.pdf`, `docs/PID500-T-2-0-01-Instruction Manual.pdf` | Selec PID500-U (this model) and PID500-T operating manuals |
| `txrail-usb.criptografado_v200.zip` | TxRail-USB configuration package (encrypted/obfuscated, not inspected) |
| `CP1W-AD_DA_MAD_TS_DRT_SRT Pages from W471-E1-04.pdf` | Omron CP1W analog / temperature / link unit pages |
| `w483_cp1e_cp2e_cpu_unit_instructions_reference_manual_en.pdf` | Omron CP1E/CP2E instruction reference |
| `cMT3072XH2_Datasheet_ENG_20240619.pdf`, `GMEC72X2N_cMT3072X2_XH2_Installation_20240619.pdf` | Weintek HMI datasheet and installation guide |
| `HMI PLC Connection Guide OMRON_CJ_CS_CP_Ethernet_FINS_TCP.pdf` | HMI-to-PLC FINS/TCP setup |
| `Chapter-43-JS-Object-and-JS-Library-UserManual-eng.pdf` | Weintek JS object/library manual |

The owner's own annotated deck is `docs/Kiln CS Fan PID.pdf` (8 slides, see §12).

**How much of each document was actually read (2026-11-14):**

| Document | Read |
|---|---|
| `docs/Kiln CS Fan PID.pdf` | All 8 pages (slide images viewed; page 8 is blank) |
| TxRail-USB manual, HMI datasheet, HMI install guide, HMI–PLC guide | Full text |
| CP1W unit pages (70 pages) | Text searched for AD/DA/MAD/TS specs; not read cover to cover |
| CP1E/CP2E instruction reference (530 pages) | Text searched: PIDAT, SCL, PWM, SPED, instruction list; not cover to cover |
| CP2E hardware and software manuals | Text searched through the Drive reader for model, ports and Modbus/PID sections; not cover to cover. The N30DT1-D is a **sourcing (PNP) transistor output** model on 24 V DC; N-type has built-in Ethernet and takes up to 2 serial option boards |
| CX-Programmer 9.81 and EasyBuilder Pro V6.10.02, offline (2026-12-09) | Observed on a new offline project, CPU type E only (no N30 entry); results and screenshots in `project/plc-explore-findings.md`, summary in `plc-memory-map.md` §9 |
| ACS560 quick-start guide | Text searched (default ABB standard macro I/O, no Modbus register data) |
| ACS560 firmware manual | About the first 236k characters only; the embedded-fieldbus (Modbus) chapter was **not reached** |
| ACS560 hardware manual (83 MB) | **Not read**: the Drive text reader returned empty content |
| Weintek JS chapter | First pages only (JS object overview; EasyBuilder Pro V6.10.01, ECMAScript 2017) |
| SigNow installer, TxRail config zip | Not inspected |

**Added 2026-11-16 from the manufacturers' sites** (full list with sources in
`connection-diagram.md` §11): `w613_cp2e_hardware_users_manual_en.pdf`,
`w614_cp2e_software_users_manual_en.pdf`, `w342_fins_commands_reference.pdf`,
`p150_cp1e_to_cp2e_replacement_guide_en.pdf`, `ACS560_firmware_manual_IGPKA216x_en.pdf`,
`ACS560_hardware_manual_3AXD50000044998_en.pdf` (83 MB), `cMT3072XH_datasheet_wachendorff.pdf`.
These were searched for specific facts, not read cover to cover. The "how much was read" table
above describes the 2026-11-14 state.

**Still only in the owner's Drive folder:** `EN_ACS560_QISG_K.pdf` (quick guide) and
`signowsetupv11900.zip` (SigNow installer).

### 11.7 New open questions from this review

- [ ] Programmed retransmission span (`A-LO` / `A-HI`) and sensor error level (`S.ERR`) of the PID500-U-C-1, and that the probe is a Pt100.
- [ ] Model, range and output signal of the P1/P2 pressure transmitters.
- [ ] Which CP1W expansion units are fitted today (needed to read the old data scaling).
- [ ] ACS560 Modbus register map, comms-loss parameters and fieldbus control profile
  (firmware manual chapter "Fieldbus control through the embedded fieldbus interface").
- [x] Whether the ACS560 is retained or replaced: it stays (decided 2026-11-14, §10).
- [ ] CM5 carrier board: Ethernet, 24 V input, RTC, hardware watchdog, DIN rail, eMMC/NVMe,
  display output. No ADC or RS-485 needed (§10, §11.5).
- [x] Ambient temperature sensor: none (owner, 2026-12-12).

## 12. Owner's "Kiln CS Fan PID" Deck: How the Existing System Is Wired

> Written before the §10 architecture was agreed. The wiring facts hold. The design
> consequences in §12.8 that assume a Pi-based replacement are superseded by §10.

Source: `docs/Kiln CS Fan PID.pdf` (8 slides, read 2026-11-14). The slides combine vendor
extracts with the owner's hand sketches. Facts taken directly from printed text are stated
plainly; readings of the hand-drawn sketch are marked **(interpretation)**.

### 12.1 Slide 1: temperature transmitter wiring

*Historical: this slide describes the Novus TxRail-USB, which is no longer used (2026-12-19); see §11.1.* TxRail-USB, Pt100/Pt1000 **3-wire** RTD on terminals 1, 3, 4. The drawing shows the **0–10 V
output** wiring (output terminals 5/6 and 7/8, load across 7/8), with the supply note
"10–30 V for 4–20 mA, 12–30 V for 0–10 V". Whether the site actually uses the voltage or the
current output is **(verify)**. See §11.1.

### 12.2 Slide 2: analog input unit (CP1W-AD041)

- Terminal layout: V IN1…4, I IN1…4, COM1…4 (for a current input the V IN and I IN terminals are linked,
  per the wiring figures). Shielded twisted pair, shield to FG.
- Accuracy table incl. extended ranges: current 0.4 % FS at 25 °C, 0.8 % at 0–55 °C, 0.8 %
  at 55–60 °C, 1 % at −20–0 °C.
- 4–20 mA: 0–6000 counts, convertible range −300…6300 (FED4…189C hex, two's complement below
  4 mA). **Below 3.2 mA the open-circuit function sets the data to 8000.** 0–10 V: same counts,
  −0.5 V…10.5 V. **Corrected 2026-11-16:** the 0–10 V range has **no** open-circuit detection.
  The manual limits it to the 1–5 V range (below 0.8 V) and the 4–20 mA range (below 3.2 mA);
  the "8,000" caption under the 0–10 V graph on the slide is a general note. A broken wire on a
  0–10 V input reads near 0 V, or about 1/3 to 1/2 of another channel's voltage when the
  transmitters share a supply.
- Set-data words n+1/n+2 (bit 15 = 1 to apply) hold per-input range code, averaging and
  input-use bits.

### 12.3 Slides 3 and 4: PLC outputs

- CP2E-N30DT1-D built-in **pulse outputs**: 4 outputs on **CIO 100.00, 100.01, 101.00, 101.01**,
  1 Hz–100 kHz, pulse + direction, continuous (speed) or independent (position) mode, with
  trapezoidal acceleration. **PWM** output: 2–6553.5 Hz in 0.1 Hz steps (or 2–32000 Hz in 1 Hz
  steps with one output), duty 0–100 % in 0.1 % steps. **PWM leaves from CIO 100.01 only**
  (`PWM(891)`, port `#1000`; W614 §13-1-1, W483 p. 2-358), which is also pulse output 1's
  terminal, so the two cannot share it. CIO 100.00 can only carry a pulse train (`SPED`/`ACC`/`PLS2`),
  not PWM.
- Terminal layout: inputs on CIO 0.00–0.11 and CIO 1.00–1.05 (18 inputs), outputs on CIO
  100.00–100.07 and CIO 101.00–101.03 (12 outputs). The `DT1` suffix means sourcing (PNP)
  transistor outputs (24 V DC supply).
- **Why this matters:** the CP2E base unit has no analog output. The owner's focus on pulse and
  PWM outputs suggested the fan speed reference may leave the PLC as pulse/PWM rather than as
  an analog voltage. **Settled 2026-12-12: a pulse train from CIO 100.00 into drive DI5** (see
  `connection-diagram.md` §6.3); a PWM-to-analog converter would have to use CIO 100.01 and AI1.

### 12.4 Slide 5: hand sketch of the architecture and the control path **(interpretation)**

- **Links:** HMI to ACS560 over **RS-485 Modbus**, labelled "status", so the HMI reads drive
  status directly. HMI to PLC over **Ethernet** (labelled "Modbus / Hostlink"; the connection
  guide in the folder says Omron FINS/TCP, so the label is probably shorthand). Three sensor
  signals go into the PLC. The PLC sends a speed signal to the drive. The drive drives the fan
  motor, with a chimney sketched beside it.
- **Control path:** `SV` (setpoint) and `PV` go into an error block `e`, then `PID`, then a
  selector. `PV` is derived from P1, P2 and T (the flow calculation). The selector chooses
  between **`min_RPM`**, the **PID output** and **`man_RPM`**, and the result is the control
  signal `CS` sent on to the drive. This matches `FanDrive`/`Command` in `fan-ctrl` (PID and
  MAN modes, clamped to motor limits). It also suggests a minimum-speed state, which in the
  Python code is `motor_min_rpm`/`pid_min_rpm` **(verify how the PLC picks `min_RPM`)**.
- A duct/stack profile sketch (not interpreted).

### 12.5 Slide 6: network and RS-485 wiring (printed)

| Device | Port | Address / pin |
|---|---|---|
| Weintek cMT3072XH | LAN 1 | 192.168.16.19 (plant network) |
| Weintek cMT3072XH | LAN 2 | 192.168.100.1 (direct link to the PLC) |
| Omron CP2E-N30DT1-D | Ethernet port A | 192.168.100.7 |
| Weintek CON A (D-sub 9 female) | Pin 1 Data−, pin 2 Data+, pin 5 GND | to ACS560 X5: **30 A−, 29 B+, 31 DGND** |

- The PLC and HMI sit on a private 192.168.100.x link; the HMI also reaches the plant LAN on
  192.168.16.x. Decided 2026-12-03: the Pi joins both as the only gateway (§10.3).
- **The HMI is wired straight to the ACS560 over Modbus RTU.** The deck labels it "status", but
  nothing in the hardware stops the HMI from writing drive control words too. This is a second
  possible control path next to the PLC speed signal (the conflict risk in §5). Under §10 the
  PLC owns the PID and the demanded RPM, the HMI is the only Modbus master on the drive, and
  the Pi never writes to the drive.
- The datasheet in `reference-docs/` is for the cMT3072XH2 while the deck names the cMT3072XH;
  confirm the fitted model on its nameplate **(verify)**.

### 12.6 Slide 7: ACS560 default I/O (ABB standard macro)

Printed terminal table, same as the quick-start guide: X1 AI1 external frequency reference
0–10 V (par. 22.11), AI2 not configured, AO1 output frequency, AO2 output current; X2/X3 DI1
stop/start (20.03), DI2 forward/reverse, DI3/DI4 constant-frequency selection, DI5 ramp
selection; relays RO1 Ready run, RO2 Running, RO3 Fault; X5 built-in Modbus RTU (B+, A−,
DGND) with termination (S100) and bias (S200) switches; X4 Safe Torque Off (both circuits
closed to run); X11 +24 V auxiliary output (250 mA max). This is the **factory default**; the
parameters actually set on the installed drive are unknown **(verify with a parameter
backup from the drive)**.

### 12.7 PLC PID instruction (from the CP1E/CP2E instruction reference)

If the old PID runs in the PLC, the likely instruction is **PIDAT(191)**: PID with autotuning.
It has more features than `fan-ctrl/pid.py`, so the cutover behaviour will differ unless
matched:

- Two-degree-of-freedom PID with a target-value filter (parameter α), not the textbook form.
- Autotuning by the limit-cycle method (stores P, I, D automatically; command bit C+9 bit 15).
- Parameters: SV, proportional **band** (not gain), integral time, derivative time, sampling
  period (10 ms units, 0.01–99.99 s), forward/reverse action, output limits, input/output
  bit range (e.g. 12 bit = 0–0FFF), and an optional 0 % or 50 % output at PV = SV.
- Bumpless transfer is **not** done on start; limit flags show when output hits the limits.
- Related scaling and averaging instructions exist (SCL, SCL2, SCL3, AVG) that may sit
  between the AD041 counts and the flow calculation in the PLC program.

The real constants and the PLC program itself are only in the CX-Programmer project.

### 12.8 What this changes for the design

- `plc_ai_error = 8000` and the `0–6000` scaling are now confirmed (§11.3).
- Sensor fault detection is per-signal and lives in the PLC (§10.5): current out of its valid
  band (below 3.2 mA is the existing detection threshold), or a voltage equivalent if a 0–10 V
  output is used. For T, the PID500 `S.ERR` level decides what a failed Pt100 reads (§11.1).
- The PLC PID is kept (§10.2). If it is ever ported to the Pi for simulation or later use,
  record the old proportional band, integral and derivative times, sampling period,
  forward/reverse sense and limits, because `pid.py` uses gains and a different form.
- The HMI-to-drive Modbus link means the drive already works over RS-485 Modbus RTU. Under §10
  the HMI stays the single Modbus master and the Pi never talks to the drive.

### 12.9 New open questions from the deck

- [x] How the PLC sends the speed reference to the drive: pulse train (SPED/ACC) from CIO 100.00
  to drive DI5, chosen 2026-12-12; PWM would only be possible on CIO 100.01.
- [ ] Whether the HMI ever writes to the drive over RS-485 (control words) or only reads status.
- [ ] Drive parameter backup: which macro and which parameters are set; comms-loss settings.
- [ ] CX-Programmer project (`.cxp`) and Weintek project (`.cmtp`): DM map, PIDAT constants,
  scaling, how `min_RPM` is chosen.
- [x] Which network the Pi joins: resolved 2026-12-03, gateway with two ports (`network-and-control-decisions.md` D1).

## 13. Programming Software for the PLC and HMI (researched 2026-12-03)

How the PLC and HMI projects are edited, and what can run on the dev machine. Vendor facts
come from a web search and are **not yet confirmed with the vendors**; items marked *verify*
need a check before buying or relying on them.

### 13.1 PLC: Omron CP2E-N30DT1-D

| Item | Finding |
|------|---------|
| Tool | CX-Programmer, supplied inside the CX-One suite |
| Edition | CX-One Lite Ver.4 covers the micro PLCs including CP2E / CP2E-N; the full CX-One is only needed for larger ranges (CJ/CS) |
| Licence | Paid, single user. A third-party blog mentions a 30-day trial; not confirmed on Omron's pages (*verify* with the distributor) |
| OS | Omron's lineup page lists Windows 7, 8.1, 10 and 11 (64-bit) |
| Install rule | CX-One Lite and full CX-One cannot be installed on the same PC |
| Minimum CX-Programmer version for CP2E-N | **9.72** (Omron release notes, "Improved Functions of CX-Programmer Ver.9": 9.72 added the CP2E-ExxDR-A, CP2E-SxxDx-x and CP2E-NxxDx-x). Installed 9.81, so met (see §13.4) |
| Offline PLC simulator in Lite | *verify* (decides how much PLC logic can be tested without hardware) |
| Open source | None. No open-source ladder editor for Omron; the `fins` Python library only talks to the PLC, it cannot program it |

### 13.2 HMI: Weintek cMT3072XH

| Item | Finding |
|------|---------|
| Tool | EasyBuilder Pro (Weintek), free download from weintek.com; some resellers gate the download |
| Simulation | Built in: offline mode (screens, objects) and online mode (against a PLC); some HMI-only features cannot be simulated |
| Open source | None that opens or runs an EasyBuilder project |
| Test stand-in | A Modbus simulator, or a simulated PLC from `sim/`, can stand in for the PLC while testing screens |
| Needed from site | Nameplate (XH or XH2) and the EasyBuilder Pro version the project was built with (see §11.4, V6.07.01 or later) |

### 13.3 Consequences

- The HMI reads PLC tags imported from CX-Programmer (§11.4), so the `.cxp` project is needed
  before HMI work can start; both projects are still on the collect-from-site list (§12.9).
- Per the deployment model, PLC and HMI changes are tested offline first (simulators) and only
  then loaded to hardware.

### 13.4 CX-One installed on the dev machine (checked 2026-12-04)

What is installed, read from the Windows uninstall list, the driver store and the install
folder. Nothing else needs installing before the first connection.

| Item | Found |
|------|-------|
| Suite | CX-One Lite Ver.4.61.1 (`CX-One_V4` 4.61.0005), in `C:\Program Files (x86)\OMRON\` |
| CX-Programmer | 9.81 (`CX-P.exe` 9.8.1.7), above the 9.72 minimum for the CP2E-N |
| CX-Server | 5.1.1.2 with its driver management tool and common driver (the release notes say to keep CX-Server in step with CX-Programmer, so it is) |
| Ethernet link | CX-Server Generic FINS Ethernet Driver 1.1.2.0: this is what a FINS/TCP or FINS/UDP connection to the PLC uses |
| USB link | Omron USB drivers staged in the Windows driver store (`omrcomusb` 1.0.11.0, "OMRON SYSMAC PLC Device" VID 0590 PID 005B; also DirectLine and AbstractControl), plus the FTDI and Silicon Labs serial drivers |
| Also in the suite | CX-Designer, CX-Integrator, CX-Drive, CX-Thermo, Network Configurator, CX-Server RT, PLC backup tool |
| Not installed | CX-Simulator (separate Omron product), so there is no offline PLC simulator on this machine; whether one supports the CP2E is still *verify* |

Not yet tested: no Omron USB device was plugged in during the check, so the USB driver has
not bound to a real CP2E and no PLC connection has been tried. Whether CX-One 4.61 is
supported on this Windows 11 build is not stated in the files checked (*verify*; if the
installer or the first connection misbehaves, run CX-Programmer as administrator).

First connection, in order of preference (the CP2E-N30 has a USB port and an Ethernet port):

1. **Ethernet**: put the laptop on the PLC's subnet, create the PLC in CX-Programmer as
   device type CP2E, network type Ethernet (FINS/UDP or TCP), and use the PLC's IP address
   (needed from site, §12.9). This also proves the FINS path the Pi will use.
2. **USB**: plug a USB cable into the PLC; Windows should bind the staged driver on its own.
   If it asks for a driver, point it at `C:\Program Files (x86)\OMRON\CX-Server\USB\10\64bit`.
3. **Always upload first**: go online, *upload* the PLC program and I/O table, and save the
   `.cxp` under a new name before changing anything. Never transfer to the PLC from the dev
   machine until the change has been reviewed (deployment model; the PLC stop and
   program-write calls stay forbidden for the Pi).
