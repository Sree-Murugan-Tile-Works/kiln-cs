# Data collection, lookup-table analysis, network test and RTD change: plan

Written 2026-12-03. Status: **plan only, nothing executed.** Four pieces of work the owner will do over the next
sessions. Each says what is needed, what is done on the dev machine first, and what needs the real hardware
(rule from `CLAUDE-COMMON.md`: dev machine first, hardware last).

| # | Work | Owner brings | Claude does | Needs hardware |
|---|------|--------------|-------------|----------------|
| 1 | Duct, tunnel and chimney survey | measurements (starting 2026-12-04) | enter into `sim/` parameters, rank by effect | no (a tape measure on site) |
| 2 | Legacy LabVIEW data analysis and lookup-table feasibility | LabVIEW logs | characterise legacy formula, test table | no |
| 3 | Network and communication test | PLC, Pi, cables, switch | write the test scripts and a simulated twin | yes, last |
| 4 | RTD (TxRail-USB) output 0-10 V to 4-20 mA | laptop, USB cable | checklist, scaling check | yes, at the bench |

Suggested order: 1 and 2 first (no hardware, and they feed the simulation and the table), 4 at the bench when
convenient, 3 last because it needs the Pi, PLC and cabling together.

---

## 1. Duct, tunnel and chimney survey

**Why:** the simulation report (`project/simulation-report.md`) ranks the placeholder parameters; duct diameter,
throat size, gas molar mass, discharge coefficient, chimney height and gas temperature at the nozzle matter most. Real numbers
replace placeholders in `sim/` and tighten every conclusion drawn from it.

**Measure and record** (write units next to every number, note the method and the date):

| Item | What to record | Used for |
|------|----------------|----------|
| Main flue to the fan | inner dimensions (diameter, or width x height if rectangular), wall thickness, material, insulation, length | draft loss, heat loss, gas velocity |
| Duct from the fan to the nozzle and from the nozzle to the chimney | same as above, plus the straight length before and after the nozzle | measurement accuracy, pressure drop |
| Venturi-type nozzle (no plate) | throat inside diameter and length, inlet cone length, inside size at P1, tap positions | `calc_pv` constants `a2`, `c` |
| Bends, dampers, transitions, tees | count, angle, radius, size change, position along the run | loss coefficients |
| Tunnel / firing-ring connection | cross-section, length, how it joins the flue, damper positions | whole-kiln model |
| Chimney | height (the docs disagree: 120 or 125 ft, so measure), base and top inner size (tapered square, 5 ft base to 3 ft top per `simulation-upgrade-plan.md`), wall thickness, material, any cap | stack effect, draft |
| Sensor positions | P1, P2 and T tap positions along the duct, height of each, length of impulse lines | `connection-diagram.md` §3.6 cable lengths, tar fouling |
| Fan | nameplate, inlet and outlet size, fan curve if available | fan model, minimum rpm question |
| Ambient | date, time, outside temperature, and a rough wind note | draft baseline |

**Method notes:** measure inner (not outer) dimensions where reachable; photograph each point with the tape in
frame; sketch the run with distances between features; note anything unreachable instead of guessing.

**Claude's step after the numbers arrive:**
1. Put the data in a new `project/site-survey.md` (table plus the sketch), flagging each value measured / estimated.
2. Update `sim/` parameters, re-run `python -m sim.report`, and report which conclusions change.
3. No standard covers this nozzle, so say what calibration or simulation is needed to fix its discharge coefficient.

---

## 2. Legacy LabVIEW data: analysis and lookup-table feasibility

**Why:** the fallback if the Pi fails is a table over (P2/P1, T) generated from `calc_pv`
(`hardware-overview.md` §10.6; the open question is one 2-D table or two 1-D `APR(069)` tables g(T) and h(P2/P1)).
Whether that works depends on what the old formula really does. `calc_pv` is a legacy empirical formula tuned
about 20 years ago and is **not** to be normalised to textbook units (`CLAUDE.md` Key Conventions).

**Data to bring:** the LabVIEW minute logs (`C:\Labview-Logs\` on the SCADA PC): P1, P2, exhaust temperature,
flow and rpm, as many months as exist, ideally including a cold start, a steady firing and a shutdown. Also the
LabVIEW VI or screenshots of the formula block if available. Copy the files, never work on the originals.

**Open facts that decide the analysis (answer from the data):**
- the units of each column (Pa or mmH2O; degC or K) and whether P1/P2 are gauge (they are, per `CLAUDE.md`);
- the log interval, gaps, spikes, sensor faults (8000 or flat-line values);
- why the formula with the VelKilnMaster constants does not reproduce the logged flow (TODO item: it gives about
  1608 or about 65 against the screenshot value 40.33); the logged Q column is the ground truth for this.

**Steps (all on the dev machine):**
1. **Load and clean.** Script in `scrach/` or a new `analysis/` folder (kept out of `fan-ctrl/`): parse, timestamp,
   mark faults, report coverage. Output a clean parquet/CSV plus a data-quality summary.
2. **Reproduce.** Compute Q from logged P1, P2, T with the legacy formula and each candidate constant set
   (`config.py` defaults, `calculation.py __main__`, VelKilnMaster) and each unit assumption (gauge vs absolute,
   degC vs K). Compare against the logged Q; pick the combination with the smallest error. If none matches,
   fit instead (see step 3) and record that the formula as written is not what ran.
3. **Characterise.** Plot Q against P2/P1 and T; check monotonicity, smoothness, where it is steep, where the
   inputs are rarely seen. Save these as the golden (characterisation) test points for `calc_pv`
   (`tests/fan_ctrl/`), pinning behaviour without changing the formula.
4. **Table feasibility test.** Build both candidates from the characterised formula:
   - 2-D table over (P2/P1, T), bilinear interpolation;
   - two 1-D tables, Q = g(T) * h(P2/P1) (works only if the formula separates; test it);
   - for each, sweep the grid spacing and the integer scaling the PLC would use (16-bit words), and measure the
     worst and mean error against the formula over the operating region seen in the logs.
5. **Decide with an acceptance number.** Owner chooses the allowed flow error in the fallback (proposal to
   discuss: within the PID's own noise, for example 2 %); the analysis answers yes/no and the smallest table
   that meets it, plus the table size in PLC memory words and what happens outside the table (clamp, not extrapolate).
6. **Report** in `project/lookup-table-feasibility.md` with plots, the verdict, and the generator script spec
   (the table generator in the TODO list is built after the verdict).

**Possible outcomes:** (a) formula reproduces the log and a small table works: build the generator; (b) formula
does not reproduce the log: first find out what the old system actually computed, then table that; (c) table
not accurate enough: keep Option A (manual RPM on the HMI) as the only fallback. The owner's stated fallback
order is A first, B second if possible, so (c) is acceptable.

**Dev-machine only.** No hardware.

---

## 3. Network and communication test (real hardware)

**Goal:** prove or disprove, on the real equipment, the network plan in `project/network-and-control-decisions.md`
(Pi with two Ethernet ports as the only gateway between the company LAN and the PLC control network) and the
FINS/TCP read and write path the Pi needs.

### 3.1 Dev machine first (before touching hardware)

1. Write a simulated PLC link with the same interface, data shape and exceptions as `KilnPLC`, per the
   deployment rule (`TODO.md` item "Build a simulated PLC link and a simulated drive").
2. Write the YAML config for addresses, ports and timeouts (no addresses in driver code).
3. Write the test script `tools/comms_check.py` (read-only first) with a `--sim` mode that runs against the
   simulated twin, and unit-test it with `pytest`.
4. Draft the Pi-to-PLC memory map (`connection-diagram.md` §10) so test steps use agreed addresses.

### 3.2 Hardware test, in this order (stop at the first failure and record it)

Read-only steps first. Each step records pass/fail, the raw response and the latency.

| Step | Test | Pass looks like | Touches |
|------|------|-----------------|---------|
| H0 | Pre-flight: PLC in the mode agreed, program and DM backed up, drive not in the loop | backup files saved | nothing live |
| H1 | Link: Pi and PLC on the control network, ping | replies, stable latency | cabling, addresses |
| H2 | TCP 9600 connects from the Pi, **not** from the company side | connects on control side only | firewall rules |
| H3 | FINS/TCP node address negotiation, read the controller status | status read returns | `fins` library |
| H4 | Read the three AD041 counts, compare with the PLC programming device value | same numbers | CP1W-AD041 |
| H5 | Read behaviour with a sensor fault: unplug a loop, expect the fault code | fault seen (8000 or out of band) | wiring |
| H6 | Write a dummy value to a scratch DM word, read it back | round trip equal | PLC memory |
| H7 | Heartbeat: Pi increments a counter, PLC logic watches it, stop the Pi and see the PLC notice | stale heartbeat detected within the agreed timeout | PLC program change |
| H8 | Failure drills: unplug the Pi, unplug the control cable, restart the PLC, restart the Pi | each matches the table in `hardware-overview.md` §10.5 | whole chain |
| H9 | Soak: run 24 h, count errors, reconnects, latency spikes | zero unexplained errors | whole chain |

**Hard limits for every test:** never call the FINS stop, run-mode or program-write calls; write only to the
agreed scratch and interface words; the Pi never writes to the drive; run/stop and E-stop stay hardwired; do the
write tests with the fan stopped or on the manual fallback, and with an attendant present.

### 3.3 What to bring and decide first
- Pi (CM5) booted and reachable (the flash is still unverified: `hardware-overview.md` §11.5.1), second Ethernet
  port (carrier board or USB adapter), a switch, patch cables.
- The PLC's IP address, FINS node and DM area free for the test; whether CX-Programmer access is available.
- The open questions in `network-and-control-decisions.md` (Q-N1 to Q-N6, Q-P0 to Q-P5).

### 3.4 Output
`project/network-test-results.md` with one row per step, the raw evidence, latencies, and any behaviour that
differs from the simulation (which is then fixed on the dev machine, never patched on the device).

---

## 4. RTD (TxRail-USB) output from 0-10 V to 4-20 mA

Planned in `connection-diagram.md` §3.5. The three changes must happen together; a mismatch gives wrong
readings, not an error.

### 4.1 Software
The TxRail-USB manual (V2.0x) names **SigNow** (PC software or phone app) and **TxConfig II** as configuration
tools. NOVUS's current download page lists **SigNow Installer (ZIP, 62.9 MB, dated 2026-11-13)** and no TxConfig II,
so SigNow is the tool to use. The page's download button is a script placeholder, so the file has to be downloaded
from a browser at
https://www.novusautomation.com/en/product/configurators/signow/downloads. After download: check it is signed
by NOVUS (file properties, Digital Signatures), install, and put a shortcut on the Desktop.

Note: `project/reference-docs/txrail-usb.criptografado_v200.zip` is **not** the configuration software; it
contains only a firmware image (`TxRail-USB.Criptografado_V200.hex`, 67 KB). Do not flash it.

### 4.2 Bench procedure (RTD disconnected from the process: the TxRail has no isolation between sensor, output and USB)
1. Record the present configuration first (sensor type, range, output, failure direction) with screenshots.
2. Set the output to 4-20 mA; confirm the programmed range matches the legacy scaling (`t_eng_min/max = 0..250`).
3. Choose the failure (burn-out) direction deliberately; record it for the fault bands.
4. Bench-check with a Pt100 decade box or a fixed resistor: compare mA out against the expected value at three points.
5. Rewire to the 2-wire loop (24 V to terminal 5, terminal 6 to `V IN3` + `I IN3` linked, `COM3` to 0 V); loop
   load limit (24 - 10) / 0.02 = 700 ohm.
6. Change the AD041 input 3 range code from `01` to `10` (CIO 103) and check the counts: 4 mA should read 0 counts, 20 mA 6000.
7. Update `eng_min/max` and the fan-ctrl fault bands (about 6190 or -75 counts for a failed TxRail, per
   `connection-diagram.md` §8) and add the wire-break band below 3.2 mA.

### 4.3 Dev machine
Update the scaling and the fault bands in `fan-ctrl` with unit tests first (counts to degC at 4, 12 and 20 mA, and
the fault cases), then the bench check above.

---

## 5. Open questions for the owner

1. Which LabVIEW logs and how many months exist, and is the VI available?
2. What flow error is acceptable in the table fallback?
3. Can the PLC be put in a known state for write tests, and who is present?
4. Is the CM5 flash verified, and does the Pi have its second Ethernet port yet?
5. Has the RTD type (Pt100 or Pt1000) and programmed range been read from the TxRail yet?

## 6. Decisions deliberately not made here
The safe RPM, heartbeat timeout, PID location and the table form stay as recorded in
`network-and-control-decisions.md` and `hardware-overview.md` §10.10; this plan only prepares the evidence.
