# Pi-to-PLC Memory Map (PID on the Pi, PLC PID as fallback)

Written 2026-12-09. Replaces the draft in `connection-diagram.md` §10, which is kept as history.
Nothing here is built, programmed or tested on the PLC.

| Tag | Meaning |
|---|---|
| **decided** | Agreed with the owner in conversation |
| **proposed** | Suggested by Claude, owner has not confirmed |
| **open** | A question or value still needed |
| **[V]** | Unverified claim: check a manual or the real PLC project |

**All D addresses are provisional.** They are placeholders until the CX-Programmer project
(`.cxp`) shows which DM words are free. The layout (two contiguous blocks, one write and one
read per scan) is what matters.

---

## 1. Control design this map serves (owner decision 2026-12-09, **decided**)

```
Healthy:  PLC counts -> Pi: calc_pv + PID -> RPM request + heartbeat -> PLC passes it on -> HMI -> drive
Pi dead:  heartbeat stale -> PLC runs its own PIDAT on table flow (H(P1-P2) x G(T)) -> HMI -> drive
```

- The Pi runs `calc_pv` and the PID and writes an RPM request every scan.
- The PLC has a selector: Pi RPM request while the heartbeat is good, otherwise the PLC PID
  output. The PLC PID works on the lookup-table flow (`hardware-overview.md` §10.6.1).
- This supersedes the earlier fallback order (manual RPM first, table second; decision 15a).
- The Pi never writes to the drive and never stops the fan.

---

## 2. Block A: written by the Pi (one FINS write per scan)

| Address | Type | Content |
|---|---|---|
| D1000 | UINT | Heartbeat. +1 after each fully successful pass (see rule H1); wraps at 65535 |
| D1001 | WORD | Pi status bits (below) |
| D1002 | UINT | Pi command: 0 = OFF, 1 = MAN, 2 = PID |
| D1003 | UINT | RPM request (output of the Pi's PID or the manual value) |
| D1004-05 | REAL | `q`, flow from `calc_pv` (low word first) |
| D1006-07 | REAL | `q_avg`, the averaged flow the Pi's PID uses |
| D1008-09 | REAL | Setpoint the Pi is using (flow units) |

Pi status bits (D1001):

| Bit | Meaning |
|---|---|
| 0 | Flow valid |
| 1 | PID output valid |
| 2 | Calculation error (a guarded `calc_pv` input failed) |
| 3 | Config reloaded this pass |

## 3. Block B: written by the PLC (one FINS read per scan)

| Address | Type | Content |
|---|---|---|
| D1100 | UINT | Demanded RPM actually passed on to the HMI |
| D1101 | WORD | PLC status bits (below) |
| D1102-03 | REAL | Table flow computed by the PLC (always, also while the Pi is in control) |
| D1104 | WORD | Drive status word, copied in by the HMI |
| D1105 | UINT | PLC PID output RPM (shadow value while the Pi is in control) |
| D1106-08 | INT x3 | Copy of CIO 2-4 raw counts: P1, P2, T (signed; 8000 = open circuit) |

PLC status bits (D1101):

| Bit | Meaning |
|---|---|
| 0 | Control source: 0 = Pi, 1 = PLC fallback |
| 1 | Heartbeat stale |
| 2 | Sensor alarm P1 |
| 3 | Sensor alarm P2 |
| 4 | Sensor alarm T |
| 5 | Table range fault |
| 6 | Safe RPM active |
| 7 | PLC PID running |

The Pi reads the counts from the D1106-08 copy, so one read per scan is enough. Reading CIO 2-4
directly also works and is all the log-only phase needs (no PLC program change).

## 4. Parameters (set on the HMI, read by the PLC)

| Address | Type | Content | Status |
|---|---|---|---|
| D1200 | UINT | Heartbeat timeout (ms) | value **open** |
| D1201 | UINT | Consecutive good heartbeats needed to return to the Pi | value **open** |
| D1202 | UINT | Safe RPM | value **open** |

## 5. Fallback table area

From D2000: the Pi-generated tables H(P1 - P2) with 12 points and G(T) with 4 points
(`hardware-overview.md` §10.6.1), laid out as `APR(069)` expects. The layout and the
floating-point settings must be read from W483 before offsets are fixed **[V]**. The Pi writes
the tables at start-up and whenever the `calc_pv` constants change; DM is non-volatile, so they
survive a power cut.

---

## 6. Rules

**Pi side**

- H1. Increment the heartbeat only in a pass that read the counts, calculated the flow, ran the
  PID and wrote block A successfully. A heartbeat from a separate thread would keep a stale
  value looking healthy.
- H2. Clear status bit 1 (and stop incrementing the heartbeat) if the PID output is invalid or
  out of range. The Pi must give up control rather than send a bad request.
- H3. Use only `memory_area_read` and `memory_area_write`. Never call the FINS stop or
  program-write functions.
- H4. Set a socket timeout; a silent link must not block the scan thread.
- H5. Floats are two words, low word first (`reverse_word_order` in the `fins` library).
- H6. Sign-convert counts above 0x7FFF; treat 8000 as an open circuit, and also band-check
  counts (a failed Pt100 on the PID500 reads its `S.ERR` level, about 6000 counts if High, not 8000; `connection-diagram.md` §8).

**PLC side (for the PLC programmer)**

- P1. Declare the Pi dead when the heartbeat has not changed for D1200 ms. Return to the Pi only
  after D1201 consecutive changes, to avoid flapping.
- P2. Range-check the RPM request before using it; if out of range treat it as a Pi failure.
- P3. Take the first-cycle flag A200.11 into account: the AD041 reports 0 for about two scans
  plus 50 ms after power-up and converts nothing until its range codes are written.
- P4. Sensor fault or table range fault: fixed safe RPM and an alarm, as in
  `hardware-overview.md` §10.5.
- P5. The PLC PID runs on table flow only; it must never use the Pi's flow value.

---

## 7. Open items

- [ ] Real free D words, from the `.cxp` (this is the main blocker). The offline CX-Programmer
  check (§9) shows the D range depends on the CPU type: D1000-D2100 is **invalid on CP2E-E**
  (D0-D1499); it is valid only on S (D0-D6999) or N (D0-D14999). Confirm the range of the real
  CP2E-N30 before fixing the map.
- [ ] **Takeover step.** PIDAT has no bumpless transfer (**confirmed** in the instruction help,
  §9). Proposed: run the PLC PID all the time
  on table flow with its output unused (warm), so there is no cold start; a small step remains
  because its integral differs from the Pi's. Alternative: start it from the last Pi RPM if
  PIDAT allows that (W474 / W483 **[V]**). **open**
- [ ] **Setpoint owner.** Proposed: the Pi owns it (dashboard `cur_cmd`) and writes it every
  pass, so the PLC PID always has the latest. **open**
- [ ] PLC PID constants. `calc_pv` now gives about 40 at the site point, against about 31 when
  the old gains were tuned, so they need retuning (`CLAUDE.md` Known Technical Debt).
- [ ] Safe RPM, heartbeat timeout, return count (D1200-D1202), and whether to hold the last RPM
  for a time before the PLC takes over (`network-and-control-decisions.md` Q-P3).
- [ ] RPM unit. The drive's standard macro takes a frequency in Hz and the project talks in RPM
  (`motor_max_rpm` 450); where the conversion happens is not written down
  (`connection-diagram.md` §8 item 19).
- [ ] Behaviour if the PLC itself fails.
- [x] Whether CX-Programmer 9.81 accepts ST for the CP2E: **only inside function blocks**, not as
  a program section (§9). Calling PIDAT, APR, SCL or FLT from ST is untested.

## 8. Dev machine versus hardware

- **Verifiable on the dev machine:** the layout and bit definitions (as a shared constants
  module), the Pi-side read and write code against a simulated PLC, the heartbeat rules H1-H2,
  the table generator and interpolation, and the takeover logic in simulation.
- **Needs hardware:** the real D addresses, the FINS socket behaviour, the PLC program
  (selector, heartbeat watch, `APR`, PIDAT), the takeover step on the real PIDAT, and the
  drills: unplug the Pi, stale heartbeat, bad sensor, lost drive link.

## 9. CX-Programmer 9.81 and EasyBuilder Pro offline check (2026-12-09)

Source: `project/plc-explore-findings.md` (screenshots in the git-ignored `learning/plc-explore/`). Everything was seen on a new
offline project, nothing saved, nothing online. **Seen on CPU type E, not on the real N30**:
the CP2E device type offers only CPU types E and S in this build (no N or N30 entry).

| Finding | Effect on this map |
|---|---|
| ST exists only as a **function block** (right-click Function Blocks > Insert Function Block > Structured Text). Insert Section on a program gives ladder only. A test block with a REAL add and an IF compiled with 0 errors and 1 warning (unreferenced block). | Main program in ladder, logic that needs maths in ST function blocks. |
| DM size by type (PLC Setup, Startup/CPU tab): E D0-D1499, S D0-D6999, N D0-D14999. | D1000-D2100 needs S or N. **open** for the real N30. |
| **PIDAT(191)** is available: S input word, C first of 41 parameter words, D output word. C = SV, C+1 P, C+2 Tik, C+3 Tdk, C+4 sampling period, C+5 and C+6 mode and range bits, C+7 / C+8 output lower / upper limit, C+9 AT bit, C+10 hysteresis, C+11 to C+40 work area. | Parameter block for the PLC PID needs 41 contiguous words. |
| The help says bumpless operation is **not performed** when PIDAT starts; no initial-output option found. | Takeover step has to preload the output or ramp (§7). |
| **FDIV is not available** on this PLC type. APR(069), SCL(194), FLT(452), MOV and XFER are. | Divide in an ST function block or scale with integers. |
| PLC Setup for CP2E-E has no Ethernet or FINS tab (tabs: Startup/CPU, Timings, Input constant, Built-in RS-232C, Built-in Input). I/O Table and Unit Setup is greyed out. | FINS node, IP and AD041 settings still to be found on the real N30. **open** |
| EasyBuilder Pro V6.10.02.497 offers the cMT3072XH (1024 x 600, COM2 RS-485 2W/4W, LAN1 and LAN2). Default driver OMRON CJ/CS/CP (Ethernet - FINS/TCP), port 9600, with timeout, turn-around delay and resend settings. | Agrees with the network plan. Which PLC type entry suits a CP2E is **open**. |

Not done: any export (.cxt, symbol table, PDF), the CX-Programmer simulator, EasySimulator, the
ABB Modbus RTU entry and COM2 settings in EasyBuilder, and the tag-import tool. A file dialog
was refused by the safety layer, so nothing could be saved.
