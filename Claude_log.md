# Claude Log

## 2026-11-13 — Process context documented
- Owner described the process: wood-fired kiln exhaust (flue gas) ducted to heat-reuse
  stages; natural draft plus chimney suction; fan used when draft is insufficient; orifice
  plate measures flow; an ambient temperature sensor is also available.
- Clarified sensors: P1/P2 are differential transmitters with the low side open to room, so
  they read gauge pressure ("gauge-via-DP"), not true absolute.
- Owner stated `calc_pv` is an empirically tweaked equation (about 20+ years old) and not in
  exact engineering units. Decision: preserve behaviour, add characterisation tests before any
  change, never normalise constants without an explicit owner decision.
- Scope: plate, instruments, kiln and chimney stay the same; the control system is changing
  first. A visual GUI simulation is planned later (to be planned in `project/` first).
- Files added: `project/process-description.md`, `Claude_log.md`.
- Files changed: `.claude/CLAUDE.md` (Process Context pointer, `calc_pv` convention note,
  tech-debt entry), `TODO.md` (new tasks).
- Owner then clarified the scope: the PLC and software are being replaced by a Raspberry Pi,
  a new HMI and a new VFD. Omron CP2E, Weintek HMI, ACS560 and the FINS link are now legacy.
- Docs updated for that: `project/hardware-overview.md` (legacy banner, legacy tags on §2 and
  §4–6, new §10 with the new system, design choices, architecture direction and safety
  requirements), `project/process-description.md` (§5, roadmap, open questions),
  `.claude/CLAUDE.md` (Process Context, Platform Constraints, Deployment Notes, `plc.py`
  row), `TODO.md` (new control-system tasks; FINS-wiring task marked superseded).
- Decisions: Pi is the single control authority; every real driver gets a simulated twin;
  addresses/ports go in YAML; safety/fail-safe design is required before commissioning.
- Left open: sensor interface, VFD model and command path, HMI model, cutover plan, power-cut
  behaviour (all listed in `hardware-overview.md` §10).
- No code changes. Open questions are listed in `project/process-description.md` §8.
- Noticed: CLAUDE.md Known Technical Debt still lists the `pid.py` set_cfg bug, the dashboard
  debug prints and "no tests exist", which `TODO.md` marks as done. Not changed here; flagged
  for a separate cleanup.

## 2026-11-14 — Add vendor-document data for sensors and control unit
- Read the owner's Google Drive vendor folder (14 files). Fully read: TxRail-USB manual, HMI
  datasheet, HMI-PLC connection guide. Partly read: CP1W analog unit pages (AD041/DA041 specs)
  and the first ~130 pages of the ACS560 firmware manual. Not read: the other PDFs.
- Anonymous curl downloads from Drive returned HTML sign-in pages (folder is not public); those
  were deleted. Used the authenticated Drive download tool instead: 8 files copied to
  `project/reference-docs/`; 6 files over its 10 MB limit could not be fetched.
- `project/hardware-overview.md`: temperature row and controller row updated; new §11 added
  (TxRail-USB specs and sensor-failure currents, CP1W-AD041/DA041 specs confirming the
  0–6000 count scaling, ACS560 Modbus/STO/PID facts, HMI datasheet facts, CM5 carrier-board
  considerations, file index, new open questions).
- `TODO.md`: new Done entry and Not Started items. No code changed.
- Decisions: CM5 notes in §11.5 are general knowledge, flagged to verify. Nothing committed.
- Left open: ACS560 Modbus register map (manual chapter not reached), P1/P2 transmitter model,
  carrier board, whether to commit the PDFs.

## 2026-11-14 (later) — Read the Fan PID deck and remaining PDFs, update docs
- Copied `Kiln CS Fan PID.pdf` from Downloads to a new `docs/` folder as asked (the first request said the repo root; the later one said docs folder, so docs/ was used). The PDF is 8 slide images with hand sketches; read by rendering pages with PyMuPDF in a throwaway venv in the scratchpad (project venv and requirements untouched).
- Read: all 8 deck pages; full text of the TxRail, HMI datasheet/install and HMI-PLC guide; searched the CP1W unit pages, CP1E/CP2E instruction reference, CP2E hardware/software manuals and ACS560 quick-start guide. NOT read: ACS560 hardware manual (Drive reader returned empty), ACS560 firmware manual beyond about the first 236k characters (Modbus chapter not reached), SigNow installer and TxRail zip contents.
- Findings added to `project/hardware-overview.md`: §12 (deck: temperature transmitter wiring, AD041 detail, PLC pulse/PWM outputs and terminal layout, architecture sketch with HMI-to-ACS560 RS-485 link, network table with IPs, ACS560 default I/O, PIDAT instruction features, design consequences, new questions); §11.1/11.3 corrections (open-circuit code 8000 confirmed at below 3.2 mA, counts are two's complement in -300..6300, 0-10 V output wiring shown, other CP1W units); §11.6 read-coverage table.
- `.claude/CLAUDE.md`: negative-values debt line now explains the two's complement and 8000 facts. `TODO.md`: new Done entry and three Not Started items.
- Decisions: sketch readings are marked as interpretation; nothing committed. Left open: how the PLC sends the speed reference, PIDAT constants, drive parameters, ACS560 Modbus register map.

## 2026-11-14 (evening) — Agree the Pi-supervisor architecture; update docs; publish approval page
- Design discussion with the owner (14 numbered questions). Outcome: the Omron PLC, Weintek HMI and ABB ACS560 STAY; a Raspberry Pi 5 CM is ADDED as supervisor. This reverses the 2026-11-13 direction that the PLC, HMI and VFD would be replaced.
- Key points: the PLC cannot do a square root (checked: no root instruction in the CP1E/CP2E instruction reference; float +,-,*,/ exist), so the Pi runs calc_pv and writes flow plus a heartbeat to the PLC; the PLC runs the PID; if the heartbeat goes stale the PLC uses a 2-D flow table over (P2/P1, T) generated from calc_pv; the HMI bridges the demanded RPM to the drive over RS-485 Modbus (single master); run/stop and E-stop are hardwired and the Pi never stops the fan; sensor fault or table failure gives a fixed safe RPM; drive comms loss gives a safe speed by the drive's own setting. Earlier answers superseded by this: Pi-side ADC, Pi commanding the drive, replacing the HMI.
- Files changed: `project/hardware-overview.md` (status banner, headings of sections 2/4/5/6, section 10 rewritten as the agreed architecture with roles, connections, fail-safe table, table design, decisions log, phases, software consequences, open questions; section 11.5 and 11.7 and section 12 notes aligned), `.claude/CLAUDE.md` (plc.py row, Process Context, Platform Constraints, Deployment Notes, negative-values debt note), `project/process-description.md` (scope, roadmap, open questions), `project/implementation-plan.md` (update banner listing superseded and still-valid parts; phases not rewritten), `TODO.md` (tasks reworded, new tasks, FINS wiring task reinstated).
- Published the shareable approval page (artifact, private until the owner shares it): https://claude.ai/artifact/QTxBwFJL4baTap6qoHf4Ba
- Not done: no code changed; implementation-plan.md phases still need regenerating after team approval; safe RPM, timeouts, PLC-failure behaviour, Pi-to-PLC memory map and ACS560 comms-loss parameters are open. Nothing committed yet.

## 2026-11-14 (night) — Process simulation: physics core
- Owner asked for a fully parametric simulation (natural draft through a hot chimney, orifice plate, fan control) with sliders, using general placeholder values; order of work: physics core + tests + commit, then GUI, run and check it, then commit.
- New package `sim/`: `params.py` (single registry of 45 parameters with default/range/unit/help, drives validation and the GUI sliders), `gas.py`, `plant.py` (closed-form flow solve from the pressure balance draft + fan curve = resistances, damped iteration for chimney cooling; dynamic plant with drive ramp, motor lag, gas inertia, thermal lag), `instruments.py` (transmitters to PLC counts 0-6000 with lag, noise, offset, open-circuit 8000 and stuck faults; controller flow estimate with wrong-Cd / wrong-gas assumptions), `loop.py` (closed loop on the real `PIDController`, `FanDrive`, `Command`, `Scaler`; safe speed on sensor fault and on OFF; conditional-integration anti-windup).
- Tests: `tests/sim/` (131 tests); full suite 254 passed. `pytest.ini` now also puts the repo root on the path so `import sim` works.
- Decisions: flow estimate in the loop is a clean orifice equation, NOT `calc_pv` (its units are unverified and its constants must not be touched); P1/P2 are gauge and go negative under suction; incompressible gas for the pressure balance; a stopped fan is a passive restriction; anti-windup lives in the sim wrapper because `PIDController` has none. All parameter values are placeholders, not site data.
- Left: GUI (next), legacy `calc_pv` in the loop, PLC/drive twins and failure drills.

## 2026-11-14 (night, later) — Process simulation GUI
- Added `sim/server.py` (Flask; background runner thread steps the loop at 1x/5x/20x/60x/200x; endpoints /api/specs, /api/state, /api/params, /api/command, /api/fault, /api/control) and `sim/static/{index.html,style.css,app.js}` (sliders generated from the registry, mode/setpoint controls, fault injection, SVG schematic with fan and flow animation tied to the real rpm/flow, four canvas charts with hover readout, light/dark theme). Run: `python -m sim.server`, open http://127.0.0.1:5002.
- Checked it by running the server and rendering the page with headless Chrome (the Claude-in-Chrome extension was not connected, so no clicking; scenarios were driven through the API and the page screenshotted). Verified: sliders reflect and change the physics (cold front + taller chimney raised natural flow above the setpoint, fan pinned at its minimum; raising the setpoint made the fan take over), P2 open circuit gives the red "Sensor fault -> safe speed" state with the controller flow blank.
- Fixes found by looking at the screenshots: chimney labels overflowed; chart time axis showed negative times; start-up dipped the fan (the real `PIDController` is positional and has no bumpless transfer) -> `ClosedLoop._bumpless_start` pre-loads the integral on entering PID (simulation-side only), with 2 new tests.
- Tests: `tests/sim/test_server.py` (10 API tests). Full suite 266 passed.
- Not done: clicking through the GUI by hand (extension offline); YAML preset files for parameter sets; legacy `calc_pv` in the loop; PLC/drive twins and failure drills.

## 2026-11-14 (night, later still) — Correct the model: heat reuse is before the plate
- Owner correction: the hot-air heat reuse happens inside the kiln's own tunnels, BEFORE the orifice plate (not between plate and fan). Order is kiln (with reuse tunnels) -> duct -> plate -> fan -> chimney.
- `sim/plant.py`: `t_gas_c` is now the gas leaving the firing zone; `plate_temperature()` applies `reuse_extraction` to give the (lower) temperature at the plate, which is also the fan inlet and chimney base temperature; the reuse-tunnel loss now sits upstream of the plate and shows in P1/P2 (not in the plate dP). `OperatingPoint.t_fan_in_c` replaced by `t_kiln_c`. `sim/params.py` labels/groups updated; GUI schematic shows the tunnels inside the kiln box; charts show kiln gas and plate gas separately.
- Tests: 5 new tests in `tests/sim/test_plant.py`; full suite 271 passed.
- `project/process-description.md` open question 1 (plate position) is answered by this; left that file's edit to the owner's pending doc changes (see below).

## 2026-11-14 (late night) — Parameter-interaction report
- Owner asked for a report on how the parameters affect each other. New `sim/analysis.py` (probes, one-at-a-time sensitivity in two views, interaction grids, measurement-error and closed-loop studies) and `sim/report.py` (figures + Markdown); output `project/simulation-report.md` and `project/simulation-report/*.png`. Regenerate with `python -m sim.report`. `tests/sim/test_analysis.py` (14 tests). All numbers in the report come from the model, so it stays in step with it.
- Main findings (placeholder values, trends not magnitudes): duct diameter and plate beta dominate (1/D^4); gas molar mass is the largest uncontrollable factor; the fan adds 1.07-1.72 m3/s depending on the draft already present; flow the loop can hold has a floor set by natural draft at minimum fan speed; heat reuse acts through extraction (less draft) and tunnel loss (deeper suction at P1/P2 together) and the two compound; P2 reaches 108 % of the placeholder transmitter range at max rpm; controller estimate errors (Cd, molar mass, P1/P2 drift) become invisible true-flow errors (about 2-5 %); with this parallel-form PID Ki sets the speed and more Kp slows the final approach; without anti-windup recovery after 10 min of saturation took 1139 s versus 8 s.
- `project/process-description.md`: plate-position question answered (reuse before the plate), roadmap status updated. That file and the other project/*.md docs still carry the owner's earlier uncommitted edits; this commit does not include them.


## 2026-11-16 — Document review, manuals downloaded, connection diagram
- Owner asked for a review of all documents (PDFs first, then project docs) for pitfalls, then for missing manuals to be fetched from the internet and a connection diagram to be written.
- Read: all project docs, `TODO.md`, the 8-slide deck (rendered to images), TxRail manual, Weintek datasheet/installation sheet, HMI-PLC guide in full; W483, the CP1W pages and the Weintek JS chapter by targeted search.
- Downloaded 7 files into `project/reference-docs/` (about 137 MB): CP2E hardware W613 and software W614, FINS commands reference W342, CP1E-to-CP2E replacement guide, ACS560 firmware manual, ACS560 hardware manual (83 MB), cMT3072XH product sheet. Searched for specific facts only, not read cover to cover.
- New `project/connection-diagram.md`: block diagram, link list, AD041/TxRail/RS-485/drive terminal tables, Ethernet plan (Pi on CP2E PORT B, proposed 192.168.100.20), drive parameters the Modbus link depends on, 22 pitfalls, site verification checklist, draft Pi-to-PLC memory map. Every line tagged manual / deck / proposed / verify.
- Facts now confirmed from manuals: CP2E-N30 has a 2-port layer-2 switch and 3 user FINS/TCP connections (+1 for CX-Programmer); DM is in non-volatile RAM; no square-root instruction but `APR(069)` does 1-D float tables; AD041 open-circuit detection only on 1-5 V and 4-20 mA; drive is frame R1 with one combined S100 switch; ACS560 58.14 defaults to Fault and 58.15 to Cw/Ref1/Ref2.
- After the owner's go-ahead, applied the doc corrections: `project/hardware-overview.md` (§6 body rewritten as decided plus two open points; §10.3 pointer and Ethernet facts; §10.5 drive comms-loss row; §10.6 two 1-D `APR` tables proposed; §10.10; §11.1 design implications; §11.2-11.6; §12.2 corrected, 0-10 V has no open-circuit detection; §12.5 authority wording and HMI model note), `.claude/CLAUDE.md` (single root venv and `requirements.txt`, target data flow added above today's, Known Technical Debt refreshed, tests line), `project/implementation-plan.md` (`fins` call shapes confirmed).
- Left as they were: `hardware-overview.md` §4, §5 and §9 (older text, still accurate as history) and the rest of `implementation-plan.md`, which is to be regenerated after team approval.
- Full test suite: 285 passed. No source code changed. Nothing committed.

## 2026-11-16 — Simulation upgrade plan written for review
- Owner reviewed the simulation and asked for more visuals and calculations, with corrections:
  the orifice plate is between the fan and the chimney; heat reuse inside the kiln is not of
  interest; the chimney is 125 ft tall, 5 ft x 5 ft at the base and 3 ft x 3 ft at the top and
  must stay parametric.
- Read all of `sim/` and `tests/sim/`. Findings beyond the owner's points: the chimney is one
  lump with a single mean temperature, and outside air has one pressure and density at all heights.
- Owner decisions: particles represent air density / pressure; write the plan to `project/` first.
- Files added: `project/simulation-upgrade-plan.md` (layout, physics, new calculations, visuals,
  files to change, tests, open questions).
- Files changed: `TODO.md` (review task; process-description correction task).
- Noted in the plan: true-scale pressure differences are under 1 % of atmospheric and would not
  show in a particle count, so the plan proposes a labelled "Exaggerate pressure" switch.
- No code changes. Implementation waits for team review and an explicit go-ahead.

## 2026-11-17 — Whole-kiln simulation plan (stage 2) written for review
- Owner pointed to `https://github.com/smtwkla/VelKilnMaster` as the source of kiln knowledge.
  Cloned it to a scratch folder (not into this repo) and read `docs/Kiln-Domain.md`,
  `docs/Kiln-Coldstart-Firing.md`, `docs/Module-DAQ.md`, the cold-start model's structure and
  the LabVIEW flow-control screenshots. Not read: refractory PDFs, the firing schedule
  workbook, most of the application code.
- Found: the kiln is a 60-firebox Hoffman ring with about 30 dampers into a main flue; firing
  schedule, damper cycle and firing plan rules; a real operating point (P1 119.2 Pa, P2 87 Pa,
  130.4 degC, 380 rpm); legacy formula constants; an existing NumPy model of gas path, draught,
  fuel and brick heating for 9 fireboxes.
- Conflicts recorded, not resolved: ACS 550 vs ACS560; LabVIEW/NI 9219 vs Omron PLC as the
  present controller; chimney 120 ft vs 125 ft; the legacy formula with the listed constants
  gives about 1608 (gauge ratio) or about 65 (absolute), not the displayed 40.33.
- Owner decision: keep the committed plan as stage 1 and add a stage 2 for the whole kiln.
- Files added: `project/whole-kiln-simulation-plan.md`.
- Files changed: `project/simulation-upgrade-plan.md` (titled stage 1, pointer to stage 2, new
  §9 with site values found), `TODO.md` (three new tasks).
- No code changes.

## 2026-11-17 — Build plan for the staged simulation build
- Owner asked for a multi-stage build plan, with a commit after each stage.
- Added `project/simulation-build-plan.md`: stages A-J, design decisions for stages A and B, the
  operating-point mismatch (about 200 Pa lost between P2 and the chimney top), and a correction to
  the legacy formula figures (31.0 or 50.9 against 40.33 on screen, not 1608 or 65).
- Read all of `sim/`, `tests/sim/` and the legacy formula defaults in preparation.
- Not done: no stage is built. Work stopped at a usage limit before stage A started.

## 2026-11-17 — Build stage A: new exhaust-path physics
- `sim/plant.py` rewritten: kiln -> fan -> plate -> restriction -> chimney; heat reuse removed;
  tapered square chimney solved in 20 slices; outside air pressure falls with height; kiln gauge
  pressure now drives flow; full pressure walk and every loss reported.
- `sim/gas.py`: barometric pressure and air viscosity. `sim/params.py`: new parameter set, with
  kiln and restriction resistance written as equivalent free areas.
- Default case gives P1 121 Pa and P2 88 Pa at 380 rpm and 130.4 degC (site: 119.2 and 87).
- `sim/loop.py`, `sim/analysis.py` and tests adapted; chimney taper study added. 303 tests pass.
- Known gaps until later stages: `python -m sim.report` does not run (stage E); the GUI drawing
  still shows the plate before the fan (stage D); transmitters are still two-sided (stage B).

## 2026-11-17 — Build stage B: site realism
- Transmitters are one-sided (0 to `p_range_pa`, default 250 Pa) and saturate at 3.8 / 20.5 mA
  (-75 / 6188 counts). Suction cannot be read.
- Drive skips the resonance band (150-210 rpm); the record flags when the shaft is inside it.
- Legacy `calc_pv` is called unchanged with the fan-ctrl default constants and shown as
  `flow_legacy`. A characterisation test pins its value at the site reading (31.007).
- Kiln disturbances: fuel-charge pulses and a damper-cycle swing of the kiln free area (off by default).
- New analysis functions: legacy value against back-pressure, lowest readable fan speed, charge
  disturbance. 332 tests pass.
- Findings from the model (placeholder values, to be checked on site):
  - P2 goes below 0 Pa under about 245 rpm, so the flow cannot be measured there. With a low
    setpoint the loop under-reads the flow and the fan hunts.
  - The default minimum speed (220 rpm) is inside that unreadable region.
  - The legacy value is not a steady function of flow in this model: it peaks near 300 rpm and
    falls at higher speed, because P2/P1 rises with back-pressure. The real system was controlled
    with this value for years, so either the real back-pressure behaves differently from the
    modelled restriction, or the legacy inputs are not plain gauge pressures. A speed step test
    on site (rpm against P1 and P2) would settle it.

## 2026-11-17 — Build stage C: calculations and profile data
- New `sim/profile.py`: stations, chimney slices, outside air at matching heights, particle densities
  (true and exaggerated x100 for the picture only) and calculations (velocities, Reynolds numbers,
  pressure budget, fan air and shaft power, heat carried and lost, draft share).
- `/api/state` carries `profile` for the latest instant only; history records are unchanged.
- At the default point: 11.2 t/h of gas, 3.0 m/s in the duct, 4.2 m/s at the chimney exit, about
  1.1 kW of fan air power, 344 kW carried above ambient, 51 kW lost through the chimney wall.
- 352 tests pass.

## 2026-11-17 — Build stage D: the new picture
- New `sim/static/scene.js`: canvas scene with the tube coloured by gas temperature, particles for
  gas density (pressure / temperature) inside the tube and in a blue sky, a turning fan, the plate,
  the restriction and the tapered chimney drawn to height scale; labels at every station and for
  the outside air at ground and at the chimney top.
- "Exaggerate pressure" switch (on by default, x100, with a NOT TO SCALE note); pressure strip along
  the path; calculations panel with a pushing/resisting pressure bar; legacy value shown as a KPI
  and a chart; resonance band shaded on the speed chart; chimney sliders show feet.
- Checked with headless Edge screenshots at the default point, at 100 rpm and at 450 rpm. Not
  checked by eye: the true-scale view (switch off), the light theme, and a narrow phone-width window.

## 2026-11-17 — Build stage E: report and documents
- `sim/report.py` rewritten for the new model; `project/simulation-report.md` and 8 figures regenerated
  (new: check against the site reading, chimney profile, legacy formula value, chimney taper).
- `project/process-description.md` §1 and §8: plate is between the fan and the chimney; site reading,
  chimney size and transmitter range recorded; the 200 Pa question added.
- `project/whole-kiln-simulation-plan.md` §7 item 4: legacy formula figures corrected (31.0 / 50.9, not 1608 / 65).
- `.claude/CLAUDE.md` test count (352), stage 1 plan and build plan status updated.
- Stage 1 (stages A-E) is complete. Stage 2 (F-J) not started.
- Left running: the simulation server started for the GUI check on port 5002 (stopping it was blocked).

## 2026-11-17 — Build stage F: kiln ring and moving schedule (stage 2.1)
- New package `sim/kiln/`: `layout.py` (60 fireboxes, 28 doors, 30 dampers, two interconnecting flues
  without tiles) and `schedule.py` (the "train": firing, pre-heating, damper, pre-drying, cooling and
  handling zones; damper raise/hold/lower cycle; door stages; paper seal; charge number).
- With the "4.5 rooms/day" schedule: 15 fireboxes firing, 4-5 dampers lifted, combined lift roughly
  constant, one round in 6.67 days. Invalid schedules are rejected.
- No physics yet. Not modelled: top-open timing, cooling fans, special damper rules at the
  interconnecting flues (not written down in the source).
- 387 tests pass.

## 2026-11-17 — Build stage G: kiln flow network (stage 2.2)
- New `sim/kiln/network.py` and `sim/kiln/params.py`: the ring as a chain of 60 units cut at the paper
  seal; openings along the tunnel (tile setting), in from the room (doors, leaks, portholes) and out
  through lifted dampers (cone-in-ring area). Solved by linearising the square-root law (tridiagonal).
- The whole kiln reduces to one equivalent opening that does not depend on suction. With 1.6 m2 per
  loaded unit it is 0.18 m2, the value stage 1 needed. `couple_to_exhaust` joins it to the stage 1
  fan, plate and chimney: P1 121-125 Pa, P2 89-92 Pa at 380 rpm wherever the fire is.
- Gas temperatures are a nominal profile by zone until stage H supplies real ones.
- Ignored: buoyancy inside the kiln, pressure loss along the main flue; handling units are treated as empty.
- 411 tests pass.

## 2026-11-17 — Build stage H: fuel, combustion, gas, tile and brick heat (stage 2.3-2.4)
- New `sim/kiln/fuel.py` (firing plan recipe scaled to 724 kg per 160 charges, conditional skip/add charges, moisture adjustment of charge weight and heating value, exponential burn-out), `sim/kiln/thermal.py` (gas followed unit by unit in its flow direction: mix, effectiveness exchange with tiles and brick, backward-Euler solids, drying held at 100 degC, outlets split in the network's proportions) and `sim/kiln/kilnsim.py` (`KilnSim`: schedule, charges, network, stage 1 fan at a fixed rpm, heat, tile replacement, energy account, records and per-unit snapshot).
- `sim/kiln/params.py`: new tile, brick, heat-transfer, fuel and operation parameters, each with its source or marked placeholder.
- Energy is booked as enthalpy above the starting ambient; fuel in = stored + exhaust + wall + latent + heat taken out with fired tiles, to about 1e-14 relative. Mass: gas to the main flue = air in + vapour + fuel burnt, every step.
- Tile replacement rule: fired tiles are swapped for green tiles (ambient, 600 kg water) 2 room units into the handling zone; the brick keeps its heat.
- Tuned placeholders (not measurements): brick 25 t per unit (Coldstart gives about 25 t; 9 t made the cooling air strip the ware and put the peak at the fire front), gas-to-tile and gas-to-brick h*A 1500 W/K each, wall loss 22 W/K per unit. Other placeholders: tile cp 900, brick cp 1000, burn time constant 240 s, porthole 0.02 m2 open 60 s, recipe shape, skip above 1000 degC, thermocouple lag 600 s.
- Result from the nominal start, 300 s step: settles within about 2 days to a travelling wave with point peak about 910 degC, exhaust 112-142 degC (12 h means), 3.3 kg/s to the fan, P1 about 125 Pa and P2 about 91 Pa (gauge) at 380 rpm, heat release 1078 kW, wall loss about 485 kW, latent about 135 kW. Heating about 16 degC/h, cooling about 13 degC/h. The hottest unit moves 9 units per day. All water is gone before a unit fires.
- One simulated week at 300 s: 8.8 s on this laptop (2016 steps). 60 s and 300 s agree within about 5 degC after 12 h; at first they did not (34 degC) because portholes were ignored at long steps; they now use their time-averaged area.
- 43 new tests in `tests/sim/test_kiln_thermal.py` (about 9 s). 454 tests pass.
- Not verified / simplified: no site temperature logs compared yet; tiles dry only at 100 degC; no radiation or conduction between units; enough air for combustion is assumed, not checked; the fan point uses network air flows and the previous step's exhaust temperature (fuel and vapour mass, a few per cent, are not passed to the fan); firewood only (no coal stages); the handling-zone brick cools only through the wall.

## 2026-11-17 — Build stage I: kiln view in the GUI (stage 2.5)
- New page `/kiln` (`sim/static/kiln.html`, `sim/static/kiln.js`, styles added to `style.css`) served by the existing Flask app, with `/api/kiln/state`, `/api/kiln/params`, `/api/kiln/upset`, `/api/kiln/control`. Links both ways between the two pages; the exhaust page and its API are otherwise unchanged.
- New `sim/kiln_runner.py` (`KilnRunner`): background thread steps `KilnSim` at a 300 s step at 10 min/s, 1 h/s or 6 h/s, with pause, restart and one simulated week of history. `KilnSim` records now carry fuel fed in the last hour (computed in Python).
- Page shows: plan view of the ring (east 1-30 on top, west 31-60 below, joined at N and S by the interconnecting flues) coloured by point temperature with legend, fire front, zone strips and names, doors, lifted dampers with lift and flow share, paper seal, tile water, charges being fed; temperature and tile water against firebox number; damper flow shares; history of exhaust temperature, flow, fan rpm, P1/P2, peak temperature and fuel per hour; controls for fan speed, travel rate, fuel moisture, charge size, ambient; upsets (skip N charges on the firing zone, hold a damper open, open a door early, clear). Placeholder notice in the header and the side panel.
- Thin client: all numbers come from Python; JavaScript only draws. The time-chart drawing is a small copy of the one in `app.js` rather than a shared module, so the existing page did not have to change.
- Checked by eye with headless Edge screenshots: dark theme at 1500 px (default run, and with a held damper, an early door and skipped charges active: the dip at the opened door and the fuel gap are visible), light theme at 1500 px after 3 simulated days (fire moved to the west battery), and the exhaust page with its new link. Fixed after looking: ring-end flues cut off, water bar hiding unit numbers in the bottom row, axis title overlap, upset colour too close to the damper colour.
- Not checked: phone width (the 420 px headless shot looked clipped beyond what the CSS explains, so it was not trusted); real browsers; keyboard use. 7 new route tests in `tests/sim/test_kiln_server.py`; 461 tests pass.
- Left running: none of my test servers (ports 5003-5005 were started under `timeout` and stop by themselves). Port 5002 is still held by the earlier server.

## 2026-11-17 — Final review of build stages H and I
- Stages H and I were built by a delegated Opus agent (owner's request); this entry is the review.
- Checked: commits touch only `sim/`, `tests/sim/` and the tracking documents (nothing in `fan-ctrl/` or
  `dashboard/`); 461 tests pass; `sim/kiln/thermal.py` and `sim/kiln/kilnsim.py` read through; an
  independent one-week run; one screenshot of `/kiln` after about a simulated day.
- Independent run (380 rpm, 300 s step): hottest unit moves 9 units per day and sits 8-9 units behind
  the fire front at about 915 degC; tile water is gone about 9 units ahead of the fire; exhaust
  110-140 degC; 3.3 kg/s to the fan; P1 122-147 Pa and P2 89-114 Pa as the fire goes round; energy
  account closes to rounding. Fuel heat goes 45 % to wall loss, 34 % to exhaust, 12 % to drying,
  4 % out with fired tiles, 6 % still warming the kiln after a week.
- Weak points found (not fixed, added to TODO):
  - Handling-zone rooms stay at 75-150 degC and green tiles are loaded into them, because brick there
    cools only through the wall. Real rooms must be cool enough to work in.
  - Wall loss (45 % of fuel) is the tuned sink that makes the peak come out right; it is not a measurement.
  - The fan sees the previous step's exhaust temperature and air flow only (no fuel or vapour mass).
  - Fixed fan speed only: the kiln model is not yet connected to the PID loop.
  - One simulated week took 21 s here (the agent measured 8.8 s); the test suite now takes about 75 s.
- `.claude/CLAUDE.md` test count corrected to 461.

## 2026-11-17 — Walkthrough report with screenshots
- Owner asked to run the GUI, take screenshots and write a report on what is what and the findings.
- Added `project/simulation-walkthrough.md` and 12 screenshots in `project/simulation-walkthrough/`:
  both pages explained part by part, six scenarios (fan slow, fan at maximum, fuel charges and damper
  swing, P2 drifting 5 Pa, settled kiln, four hours without fuel), ten findings, site actions.
- `sim/static/app.js` and `kiln.js`: two address options, `?theme=light` and (exhaust page)
  `?exaggerate=0`, so those views can be opened directly. They let the true-scale view and the light
  theme be checked by eye, which was outstanding from stage D. Both look correct.
- Kiln screenshots were taken from a separate server instance so the owner's open session was not disturbed.
- Still not checked: phone-width windows.

## 2026-11-17 — PID and fan edge-case report
- Owner asked to run the simulation and report on the PID and fan side: edge cases, what the existing control loop
  implies, and improvements in engineering units. Read the code first, listed the files, got the go-ahead, then wrote.
- Ran `pytest tests/sim` (337 passed before the new tests; 37 added) and a new campaign, `sim/pid_edge_cases.py`.
  It compares three controllers on the same plant: "prod" (a re-implementation of `main.py`'s logic around the real
  `PIDController`/`FanDrive`/`Command`), "sim" (the GUI loop, which patches the PID from outside) and "eng" (a
  prototype PID in engineering units, rpm out, m3/s in).
- Added `sim/pid_edge_cases.py`, `tests/sim/test_pid_edge_cases.py` (37 tests, about 2 min, many pin today's bugs and
  are marked "today"), `project/pid-fan-report.md` and three figures in `project/pid-fan-report/`.
- Findings, most serious first: the daemon raises `AttributeError` on the first PID scan (`plc.FlowData.q_avg` is a
  class attribute that does not exist); `PID <sv>` never sets the setpoint; the PID controls on the legacy value, which
  falls with fan speed above ~290 rpm so the loop has the wrong sign at the site operating point (runs to 450 or
  220 rpm); no anti-windup (1740 s of overspeed after 600 s of saturation); NaN becomes 450 rpm; empty/None command
  kills the DAQ thread; gain edits, MAN->PID and sensor-fault recovery kick the fan; OFF = 0 rpm.
- Not wrong: the happy-path tuning (no overshoot, ~50 s settle), scan interval 0.2-5 s, and plant gain varies only
  17 %, so gain scheduling is not needed. An earlier TODO note says ~19 min windup recovery; this campaign measures
  29 min for a different scenario (setpoint 6.0 for 600 s); both are the same effect.
- No file in `fan-ctrl/` was changed. Nothing committed. Open decision for the owner: what the PID should control on.

## 2026-12-02 — CM5 eMMC reflash preparation
- Hardware stage: CM5 on its IO board, USB-C to the Windows laptop, J2 jumper fitted for flashing mode.
- rpiboot (with `mass-storage-gadget64`) and Raspberry Pi Imager installed. The first two rpiboot attempts stuck
  halfway; unplugging the USB-C cable for 5 s and replugging it directly into the laptop, with rpiboot running, fixed it.
- The eMMC now shows as `mmcblk0`, 29.1 GB (Disk 1) with the old OS on it. Owner asked whether the old OS was the
  problem: it is not; Imager overwrites it.
- Owner chose hostname `KILNpi` and user `admin`. The login details are in a new git-ignored `secrets.yaml` at the
  project root (`secrets.yaml` added to `.gitignore`, checked with `git check-ignore`); no tracked file holds the
  password. It should be changed to a strong one before the Pi joins the site network.
- Docs: new `project/hardware-overview.md` §11.5.1 (procedure, Imager settings, post-flash steps), pointer in §11.5
  and in `.claude/CLAUDE.md` Deployment Notes, two `TODO.md` items. No `.claude/Doc-Index.md` exists, so the docs were
  chosen by hand (`/update-docs init` would create it).
- Owner then ran Imager and reported the flash as done. Checked from the laptop (USB-C only): `mmcblk0` gone
  (Imager ejects it), no Raspberry Pi/Broadcom USB device, `KILNpi.local` not resolved and no ping reply. Expected:
  a booted Pi OS uses the IO board's USB-C for power only. The flash is therefore **not verified**.
- Next session: ask whether J2 is removed and what a monitor shows; preferred check is Ethernet + SSH with the
  command list written into `project/hardware-overview.md` §11.5.1 "Verifying the flash".
- `secrets.yaml` (git-ignored) holds the CM5 login. Owner is rebooting the laptop; rpiboot is not needed again
  unless J2 is refitted.
- Nothing committed; changed files: `.gitignore`, `.claude/CLAUDE.md`, `Claude_log.md`, `TODO.md`,
  `project/hardware-overview.md`.

## 2026-12-02 — Sensor relocation: 4-20 mA loops and field cabling documented
- Owner plans to move the pressure transmitters and the RTD closer to the process and asked what cable suits four
  4-20 mA loops. Advice given: shielded twisted pair, one pair per loop, 1.0 mm² (18 AWG), shield grounded at the panel
  end only, separate routing from VFD/motor cables, high-temperature jacket (FEP/PTFE or silicone) near the duct.
- New facts from the owner: pressure transmitter is a GEMS 5266250LBHT1C (±250 Pa, 24 V DC, 4-20 mA); the TxRail-USB is
  currently in 0-10 V mode and must be switched to 4-20 mA; all four sensor loops are 4-20 mA.
- Docs updated (no code changed, nothing committed): `project/connection-diagram.md` (new tag [O], L1 row, channel plan,
  §3.4 GEMS and count scaling table, §3.5 TxRail change steps, new §3.6 relocation diagram, cable spec table, loop
  voltage check, §9 checklist); `project/hardware-overview.md` §11.2; `TODO.md` (one new Not Started item).
- Unverified and flagged [V]: GEMS datasheet (2-wire or more, minimum supply, whether 12 mA is zero pressure), run
  lengths, TxRail enclosure vs head-mount, ambient sensor type, real channel order.

## 2026-12-03 — Network separation decided (Pi as gateway), PID-on-Pi proposal documented
- Owner wants the Pi reachable from the company LAN and the PLC isolated on its own network. Three ideas discussed:
  Idea 1 (PLC behind the HMI, switch in front), Idea 2 (VLANs on one managed switch), Idea 3 (Pi with two Ethernet
  ports as the only gateway). Owner chose Idea 3: it keeps the Pi's direct FINS link to the PLC, isolation is physical
  and no managed switch or HMI relay is needed. Ideas 1 and 2 would stop the Pi talking FINS to the PLC unless the HMI
  routes between its ports (not known, unverified for the cMT).
- Owner also proposed moving the PID back to the Pi with a fallback when the Pi fails (manual RPM on the HMI, or a
  lookup table). Documented as **proposed**, with Option A (manual RPM, bumpless handover) recommended first and the
  two meanings of the lookup table (flow table + PLC PID vs open-loop RPM table). Would supersede decisions 8 and 13.
- New file `project/network-and-control-decisions.md` (decision record with diagrams, comparison, Pi hardening rules,
  address plan, residual risks, every question asked and its status). Updated `project/connection-diagram.md` (§1.1,
  L3/L10, address table, §4 note, §9 checklist), `project/hardware-overview.md` (§10.3, §10.7 decisions 14-16, §10.9,
  §10.10, §12 pointers), `.claude/CLAUDE.md` (Deployment Notes), `TODO.md` (3 items).
- Open questions recorded, owner will answer later: Q3, Q5, Q6, Q-N1..Q-N6, Q-P0..Q-P5. Claude could not open the
  approval artifact (no claude.ai OAuth token for the Docs tool), so it was not updated; its content is now stale
  (sensor signal types, network, PID location).
- No code changed. Nothing committed.

## 2026-12-03 — Fallback order and Pi robustness plan documented
- Owner answered part of the open PID questions: Option A (manual RPM on the HMI) is the first fallback, Option B
  (lookup table) second if possible; the kiln is attended 24 h but not to be relied on fully; the PLC PID is kept, and
  whether it backs the flow-table fallback is decided at the next step.
- Owner asked for ways to make the Pi very robust (24/7, negligible downtime, auto-update and restart). New file
  `project/pi-robustness-plan.md`: hardware, storage (read-only overlay, SQLite backup/prune), software (systemd,
  watchdog fed after a full PID pass, PLC-side clamp), update policy (OS security patches automatic, app libraries
  tested and released, scheduled reboot with a maintenance flag, A/B rollback), monitoring, redundancy tiers (cold
  spare recommended), failure drills. Stated honestly that a single Pi means a short control gap on every reboot.
- Updated `project/network-and-control-decisions.md` (D2.4 owner decision, Q-P2 and Q-P5 statuses),
  `project/hardware-overview.md` (§10.7 decision 15a), `TODO.md` (2 items).
- Open, owner will answer: R1-R4 in `project/pi-robustness-plan.md`, plus the remaining Q items.
- No code changed.

## 2026-12-03 — Simple and advanced views for the duct simulation
- Ran `python -m sim.server` (http://127.0.0.1:5002) at the owner's request.
- Added a Simple | Advanced toggle (remembered in the browser; `?view=advanced` overrides). Advanced is the previous page unchanged.
- Simple view: "Main settings" sliders (`t_amb_c`, `t_gas_c`, `kiln_gauge_pa`, `kp`, `ki`, `kd`), mode and setpoint bar, the process picture, and six dials beside it: fan rpm (commanded tick, resonance band), flow (setpoint tick), PID output, P1, P2, gas temperature. P1/P2 are dials only (outputs of the physics, not inputs) per the owner.
- Files: `sim/static/gauges.js` (new), `index.html`, `app.js` (sliders now a list per name so one parameter can appear in both views), `style.css`, `tests/sim/test_simple_view.py` (new: simple settings and dial keys must exist).
- Tests: `pytest tests/sim` 377 passed; `node --check` on both JS files OK.
- Incomplete: not looked at in a browser (Chrome extension not connected), so layout and dial look are unverified.

## 2026-12-03 — Stage 2: visual check of the simple view
- Chrome extension was not connected, so took headless Chrome screenshots (light/dark, wide, narrow, advanced) instead.
- Found and fixed in `sim/static/gauges.js`/`style.css`: dial title overlapping the top tick label, side tick labels sitting on the arc, odd tick values (113, 188). Ticks are now round numbers, labels are placed outside the arc, the marker caption sits under the unit, dial panel widened to 400 px.
- Advanced view unchanged and fine; narrow width stacks to one column.

## 2026-12-03 — Plan for site data, LabVIEW analysis, network test and RTD change
- Owner will measure ducts, tunnels and chimney (hand over 2026-12-04), bring old LabVIEW pressure/temperature data to
  judge whether a lookup table is feasible, run a real hardware network test, and change the TxRail-USB output to 4-20 mA.
- New `project/data-and-comms-test-plan.md`: survey checklist, analysis steps and table feasibility test, ordered
  hardware communication test (read-only first), RTD bench procedure, open questions. Each part split into dev-machine
  and hardware work. `TODO.md` updated with the four pieces.
- Software search for the RTD change: manual names SigNow and TxConfig II; NOVUS's download page lists only
  "SigNow Installer" (ZIP, 62.9 MB), and its download link is a script placeholder, so it could not be fetched
  automatically. Not installed, no Desktop shortcut yet; owner to download in a browser (or give the path) and the
  installer's signature is then checked before installing.
- Found `project/reference-docs/txrail-usb.criptografado_v200.zip` contains only a firmware .hex (not the
  configuration software); listed without extracting. Not to be flashed.
- No code changed. Nothing committed.

## 2026-12-03 — Stage 3: dial correctness
- Dials show a red value with "below range" / "above range" when outside their scale (instead of silently pegging); the owner chose dials-only for P1/P2, so no red band was added, the caption does the job.
- State captions: fan dial (OFF safe speed, sensor fault safe speed, in resonance band), flow (stalled), PID output (not in control), P1/P2/temperature ("true value, sensor fault" only on the faulted channel, from the page's fault state).
- Pure logic (`rangeState`, `niceTicks`) is exported from `gauges.js` when loaded under node; `tests/sim/test_gauges_logic.py` runs it with node (skipped if node is missing) and pins the status names used by the dials.
- Checked in headless Chrome by temporarily forcing OFF, a P1 open-circuit fault and a 400 degC gas temperature, then restored the running sim to PID 3.6, no faults, 204 degC.

## 2026-12-03 — Stage 4: charts in the simple view
- Flow (true, estimate, setpoint, natural draft) and fan speed charts now show in the simple view under the picture, so the PID can be watched settling while Kp/Ki/Kd are tuned; the other three charts stay advanced-only (`SIMPLE_CHART_IDS` in `app.js`, pinned by a test).
- Run/Pause/Restart/speed were already in the control bar shared by both views; confirmed visible in the screenshots.

## 2026-12-03 — Stage 5: docs for the simple view
- `project/simulation-build-plan.md` status table gets row K; `.claude/CLAUDE.md` test count (515) and the simulation line mention the Simple / Advanced toggle; `TODO.md` item marked done with the browser check now covered by headless screenshots.

## 2026-12-03 — Item A: side menu on every page
- Owner wants it local only for now (no hosting, so the per-visitor sessions item is dropped) and one merged GUI: the chimney page is the main page, a left side menu (`sim/static/nav.js`, CSS in `style.css`) links to the whole-kiln page, each entry with a small "open in new tab" link; it becomes a top bar on narrow screens. The old header chip links were removed.
- `tests/sim/test_site_nav.py` (new), `test_kiln_server.py` updated for the menu. Checked in headless Chrome: wide and narrow, kiln page, simple view.
- Dial tick labels nudged inward so "200" is not clipped.

## 2026-12-03 — Documented the day's simulation changes and pushed
- Docs: `project/simulation-build-plan.md` row L (side menu), `.claude/CLAUDE.md` (520 tests, side menu, shared-simulation caveat), `TODO.md` (side menu done; About page and hosting recorded as not started).
- Commits today, one per major change: simple view with dials, dial layout fix, out-of-range and fault states, flow and rpm charts, build-plan docs, side menu.
- Pushed to origin/main at the owner's request.

## 2026-12-03 — About and approval page
- New `/about` page (`sim/static/about.html`, route in `sim/server.py`, menu entry in `nav.js`, styles in `style.css`): what the project is, how to try the simulation, architecture diagram, who drives what, fail-safe table, decisions, execution plan and the questions that need an answer. Written from `hardware-overview.md` §10, `network-and-control-decisions.md` and `pi-robustness-plan.md`; badges use the docs' own decided / proposed / open labels; IP addresses and device logins are left out. It replaces the stale approval artifact, which could not be read.
- `tests/sim/test_about_page.py` (5 tests): served, in the menu, sections and contents list, only the three badge kinds, links resolve, no addresses or logins.
- Restarted the local server so the new route is live. Checked in headless Chrome. Inline links were unreadable in the dark theme and were fixed.
- The page is a copy of the docs and will go stale if they change.

## 2026-12-03 — GitHub Pages build, stages 1-3 (branch `showcase`)
- Plan (owner approved): run the same Python in the browser with Pyodide (bundled in the repo), publish with GitHub Pages. Work happens on branch `showcase`; `host` is the production branch that deploys after a pull request.
- Stage 1 (`f29899a`): `SimRunner.tick` and `KilnRunner.tick` replace the thread loop body; the thread calls them every 0.1 s. Needed because the browser has no threads.
- Stage 2 (`9442824`): all `/api/...` logic moved to `sim/web_api.py` (`SimApi.handle`, `handle_json`, `tick`); Flask has one catch-all route that calls it. Existing tests unchanged and passing; new parity tests.
- Stage 3: `sim/static/api.js` is the one transport (fetch locally, a worker message when the page has `data-build="static"`); `app.js` and `kiln.js` no longer carry their own `api()`. Tested under node with a fake fetch and a fake worker. Local use unchanged (checked in headless Chrome after restarting the server).
- Pyodide bundled (`dfb296d`): the official npm package `pyodide` 314.0.8 (five base files, 13.5 MB, MPL-2.0) in `sim/static/pyodide/`, with `CHECKSUMS.txt` (SHA-256 from jsDelivr, verified at download) and a test that re-checks them. Owner approved the download.
- Stage 4a (`669d535`): `SimRunner` moved to `sim/runner.py` (re-exported from `sim.server`); `sim/browser_entry.py` builds both simulations with no threads and a stand-in `sqlite3` module (Pyodide ships sqlite3 separately; `fan-ctrl/config.py` imports it but the simulation never opens a database). The test caught that the stand-in needs a `Connection` class because `config.py` names it in signatures.
- Stage 4b: `sim/static/worker.js` (module worker: loads Pyodide, unpacks `pysrc.zip`, answers api calls with `SimApi.handle_json`, ticks both simulations from a 100 ms timer), static mode in `nav.js` (menu links use the page files), `tools/build_pages.py` (writes `site/`: pages with relative addresses, `static/`, `pysrc.zip`, `.nojekyll`; `site/` is git-ignored). Tests: the zipped sources run on their own in a clean interpreter with flask, matplotlib, sqlite3 and numpy blocked.
- Verified for real: built `site/`, served it with `python -m http.server`, drove headless Chrome through its debugging protocol (the simple `--screenshot` flag cannot wait for real downloads). Engine ready in about 4-5 s locally, no console errors, chimney page advances, Manual mode and the Kp slider work through the worker, kiln page advances to day 0 04:05, menu links resolve to the files. Not yet checked: behaviour on the real github.io host and on other browsers.

## 2026-12-03 — GitHub Pages build, stage 5: deployment and documentation (branch `showcase`)
- `.github/workflows/pages.yml`: pull requests to `host` run the full tests and a build; only a push to `host` uploads and deploys; minimal permissions (deploy job only gets pages and id-token write); only GitHub's own `actions/*` at major versions, no secrets. `tests/sim/test_pages_workflow.py` guards all of that.
- `project/publishing.md`: how it works, the branch model (`showcase` for work, `host` for production via pull request, `main` as before), the one-time admin settings that cannot be done from code (Pages source, environment branch rule for `host`, branch rule on `host`), the update routine, and limits. `README.md` expanded from one line; `CLAUDE.md`, the build plan (row N) and `TODO.md` updated.
- Not done and not possible from here: enabling Pages and the environment/branch rules (admin settings; `gh` is not installed and no token is available), so the site is built and verified locally but not live.

## 2026-12-04 — Pi network bring-up: Ethernet works, SSH tool built, Wi-Fi unresolved
- Pi (hostname `KILNpi`, user `admin`) booted and reachable. Console showed `eth0` down; the Ethernet cable was faulty (no link LED on either end). Replacing it gave a 1 Gbps link.
- Direct link, no switch: Pi `eth0` NetworkManager profile `kiln-direct` = 192.168.100.20/24, no gateway, autoconnect (the Pi's address in the control-network plan, D1.9); laptop `Ethernet` adapter = 192.168.100.50/24, no gateway. Ping and SSH port 22 verified from the laptop.
- New `tools/pi_ssh.py` (dev machine only): `run`, `put`, `get` over paramiko; login read from `secrets.yaml`, never printed; host key pinned in `~/.ssh/kilnpi_known_hosts`; sudo via `sudo -S`; PLC stop/run-mode/program-write names always refused; SSH-cutting commands (network, firewall, ssh, passwd, reboot) refused unless `--allow-network-change`. Adds `tools/requirements-tools.txt` and `tests/tools/test_pi_ssh.py` (60 tests). Found and fixed a too-loose write-to-/etc pattern while using it. Full suite 626 passed.
- Wi-Fi (`LRL-Home`, 2.4 GHz channel 8, one AP): WPA handshake completes every time, then DHCP gets no reply for 45 s, NetworkManager drops the link and retries. Signal is about -78 dBm (quality 31/70); power is fine (`throttled=0x0`). It got a lease once (192.168.1.24). Changes made to the `LRL-Home` profile: `802-11-wireless.powersave 2`, `connection.autoconnect-retries 0`, `ipv4.dhcp-timeout 180`, `ipv4.may-fail no`. None fixed it. Pi Wi-Fi MAC 2c:cf:67:d4:96:6b.
- Not done: Wi-Fi fix. Needs a router-side look (DHCP lease table, MAC filter, pool size), a DHCP reservation or a static address, and a better signal. No tcpdump on the Pi and no internet to install it. The temporary login password from `secrets.yaml` is still in use and must be changed.
- Wi-Fi follow-up (same day): checked the router side from the laptop: 24 devices answer on 192.168.1.0/24 (1-5, 15-20, 64-65, 150s, 200s); 192.168.1.24, the old lease, is held by another device, so it is not usable. Set a static address on the `LRL-Home` profile: 192.168.1.230/24, gateway and DNS 192.168.1.1, IPv6 off. The `brcmfmac` driver could not be reloaded (held open by the supplicant), so the Pi was rebooted, which cleared a stuck scan. After the reboot the Pi preferred the router's 5 GHz radio (channel 36, 20-24%) and the router rejected it (status 16); the profile is now locked to 2.4 GHz (`802-11-wireless.band bg`).
- Wi-Fi result: associates and activates with the static address, laptop ping to 192.168.1.230 got 4/4 replies (25-231 ms) and port 22 was open, but the link drops about once every few minutes (`locally_generated` disconnects), the Pi's own ping to the router over `wlan0` was lost and an SSH session over Wi-Fi failed ("No existing session"). Signal about -79 dBm. Conclusion: Wi-Fi is best-effort only; use Ethernet (192.168.100.20) for pushing code and tests. Real fix would be signal: Pi position, an antenna, or a USB Wi-Fi adapter. Profile changes now in place: powersave off, autoconnect retries unlimited, static IPv4, band 2.4 GHz.

## 2026-12-04 — CX-One Lite installed and checked on the dev machine
- Owner installed CX-One and pasted Omron's "Improved Functions of CX-Programmer Ver.9" release notes. Checked the machine (read-only): CX-One Lite 4.61.1, CX-Programmer 9.81 (`CX-P.exe` 9.8.1.7), CX-Server 5.1.1.2, FINS Ethernet driver 1.1.2.0, Omron USB drivers (`omrcomusb`, DirectLine, AbstractControl) already in the driver store, FTDI and Silicon Labs serial drivers present. No Omron USB device plugged in, so the USB driver is staged but untested.
- Answer to "anything else to install?": no. Only CX-Simulator is absent (separate product; no offline CP2E simulation yet, support unverified).
- Release notes: 9.72 first supports the CP2E-NxxDx-x, so the minimum version for our CP2E-N30DT1-D is 9.72 and 9.81 meets it. 9.81 adds password-protected `.cxps` project files; an `.cxps` cannot be opened without the password.
- `project/hardware-overview.md`: §13.1 minimum-version row filled in; new §13.4 (what is installed, what is untested, first-connection steps with upload-before-anything-else).
- `TODO.md`: install recorded; new task to connect and upload the PLC program.
- No code changes; docs only, so the test suite was not re-run.

## 2026-12-05 — Historical weather download for the chimney comparison
- Owner wants past weather at the kiln (Sree Murugan Tile Works, Pavoorchatram) to compare with the old control system's data (2020 to today, IST). Chose Open-Meteo's free archive API (no account or key); no browser or sign-in was needed.
- New `tools/fetch_weather.py`: hourly ERA5 (about 25 km) and ERA5-Land (about 9 km), one request per model per year, retries on 429/5xx, stores to `data/weather.db` table `weather_hourly(timestamp, model, ...)` (git-ignored), re-runs keep existing rows. New `tests/tools/test_fetch_weather.py` (21 tests, no network). Full suite 647 passed.
- Ran it: 60,581 hourly rows per model, 2020-01-01 to 2026-11-29 (the newest days are not published yet and were skipped; re-run later to fill them). The API rejects today as an end date, so the default end is yesterday.
- Findings: ERA5-Land returns only temperature, humidity and dew point; pressure, wind, cloud, rain and solar are NULL for it, so ERA5 is the only source for those. ERA5 grid cell was 9.0N 77.5E and ERA5-Land 8.9N 77.4E, both reported at 141 m. Over the common hours ERA5 is on average 2.15 C warmer than ERA5-Land (mean absolute 2.18 C) and 5 points lower in humidity, so the ghat terrain matters and the choice of model is not neutral.
- Coordinates 8.93, 77.38 are approximate; the exact kiln position is still to be confirmed.

## 2026-12-05 — Weather data overview picture and source documentation
- Owner asked what the weather data holds and wanted wind speed plus a graphic overview. Wind was already downloaded (ERA5: wind speed at 10 m and 100 m, gusts at 10 m, direction at both heights); no new download needed.
- New `tools/plot_weather.py`: reads `data/weather.db` read-only and writes `project/weather-overview.png` (tracked, about 0.8 MB): seven time-series panels (temperature and dew point, humidity, wind, pressure, cloud, solar, rain; daily mean with min-max band, rain as daily total) plus a wind rose and average wind by month and by hour. Colours are dataviz slots 1 to 3 (validator passed; the contrast warning is covered by legends). Legends sit above the plots after a first render showed them covering lines.
- New `tests/tools/test_plot_weather.py` (14 tests, synthetic database): daily/cycle queries, column-name whitelist, rose sums to 100 % and north wraparound, PNG written. Full suite 661 passed.
- `tools/fetch_weather.py`: docstring corrected. ERA5-Land returns only temperature, humidity and dew point (not just "no cloud, 100 m wind, gusts").
- New `project/weather-data.md`: source (Open-Meteo reanalysis, not a station), requested point 8.93 N 77.38 E, returned grid cells (ERA5 9.0 N 77.5 E, ERA5-Land 8.9 N 77.4 E, 141 m), variables by model, cautions. Grid-cell figures are from the earlier download log, not re-queried today.
- Still open: confirm the exact kiln lat/lon and re-fetch if it differs.

## 2026-12-05 — Weather coordinates: decided to keep the data
- Owner asked for a re-fetch at the exact kiln position. Web search found only the registered address (10/710 Surandai Road, Pavoorchatram 627808) and the town centre (8.91444 N, 77.37778 E, Wikipedia), not the kiln itself.
- Checked with the Open-Meteo API (one-day requests): the current point, the town centre and a point 3 km south-west all return the same grid cells (ERA5 9.0 N 77.5 E, ERA5-Land 8.9 N 77.4 E); only the reported elevation differs (141 vs 155 m, about 0.1 C). Owner decided to keep `data/weather.db` as it is.
- `project/weather-data.md` records the decision and when a re-fetch would be worth it; `TODO.md` weather item updated. Docs only, tests not re-run.
- Owner supplied the exact kiln position from Google Maps: 8.918431 N, 77.383613 E. One-day API test: same grid cells (ERA5 9.0/77.5, ERA5-Land 8.9/77.4), elevation 149 m, same temperatures as the requested point. Data still kept as downloaded; position recorded in `project/weather-data.md`. `tools/fetch_weather.py` defaults left at the approximate point (not changed).

## 2026-12-06 - Old control-system logs: unzip, tools, legacy formula, weather comparison
- Owner supplied `data/kiln_fan_cs.zip` (zip inside zip: `ASCII.zip`, `Labview-Logs.zip`). Unzipped to `data/kiln_fan_cs/` and added `kiln_fan_cs.zip` and `kiln_fan_cs/` to `data/.gitignore` (first attempt joined two lines because the file had no final newline; fixed and checked).
- Found what the data is. LabVIEW logs: 2,320 daily files, 3.3 million per-minute rows 2020-07-22 to 2026-11-27, columns temp, q, rpm, p1, p2. ASCII logs: 10,117 CSVs, 2.9 million per-minute rows 2020-10-03 to 2026-03-25 of the 60 firebox temperature points P01 to P60 plus the exhaust temperature (the owner thought it was room temperatures; the VelKilnMaster `DAQFactory Channel Table.csv` shows they are the 60 fireboxes).
- New tools: `tools/kiln_logs.py` (loaders, `.npz` cache), `clean_logs.py` (flags, nothing deleted), `legacy_flow.py`, `compare_legacy_flow.py`, `weather_vs_kiln.py`; 51 tests in `tests/tools/`; full suite 712 passed. Run as `python -m tools.<name>` (they import each other as a package).
- Legacy formula: fits the logged q from July 2021 to Nov 2026 to 0.18 % rms with absolute pressure (gauge + 101325 Pa), T + 273, `* 1000` outside the root, A2 = 0.6096 squared. The repo's `calc_pv` (config defaults, gauge pressures) is 2.2 times off with 6 % scatter. `calc_pv` NOT changed (CLAUDE.md forbids it before golden tests; owner to decide). Before July 2021 q is on another scale (0.0413 of the formula, 2.3 % scatter): unresolved.
- Timezone: ASCII stamps are local clock stored as UTC. First version added +5:30 and was wrong; found by comparing PC outage times in both sets (they match to the minute only with no shift). Loader and test corrected.
- Abnormal data: garbage values (temp -2.4e13, p1 230,882, rpm -385 and 12 million), ASCII error codes 0 and 65535. The November 2026 data the owner doubted is the kiln stopping: fan fell from 400+ rpm on 1 Nov to -385 from 8 Nov and the rest is cooling to ambient (4 Nov to the end). Also found stops in 2021, 2022, 2024, 2025 and several in Jul to Sep 2026, and that the fan sat at 400 to 446 of 450 rpm in 2026. First stuck-sensor check wrongly flagged steady rpm (17 % of 2026); rpm removed from it.
- Weather is hourly, the logs per minute, so logs are averaged per hour. Findings: afternoon fan speed +3 % (about 10 rpm) about 2.5 h after the ambient peak while q stays constant; wind moves p1 and p2 together but not their difference or q; the weather explains only a few points of fan-speed variance (R2 0.34 against 0.29 without weather). `project/weather-vs-kiln.png`.
- Wrote `project/kiln-log-data.md` (format, units with evidence, formula, quality, weather, open questions), linked from `project/weather-data.md`; `TODO.md` and the two debt lines in `.claude/CLAUDE.md` updated.
- Note: `python -I` breaks the package imports, so the tools are run with `-m`. A Windows text-mode edit briefly wrote a lone byte for a degree sign in `TODO.md`; found by a UTF-8 check and repaired.
- Not done: golden tests and change of `calc_pv`; the pre-July-2021 formula; firebox profile analysis (P01 to P60 vs kiln firing).

## 2026-12-06 - calc_pv changed to the legacy LabVIEW form, with golden tests
- Owner approved after a file-by-file plan. Before starting I corrected my own earlier figure: `calc_pv` was 2.2 times off the old logs with T in deg C, but 1.29 times off with T in kelvin as `sim/instruments.py` fed it (6 % scatter either way).
- `fan-ctrl/calculation.py`: `calc_pv` now uses r = (P2 + 101325) / (P1 + 101325), T1 = T + 273 (input is deg C), and the `* 1000` outside the root; `ATMOSPHERE_PA` and `KELVIN_OFFSET` are fixed module constants (not config rows, so no `config.db` migration). Still raises ValueError where there is no real result (P2 above P1); guarding is the separate debt item. `__main__` example fixed (R typo 8.3245, now the front panel example, 39.85). `config.py` defaults untouched (z differs from LabVIEW by 0.008 %, indistinguishable).
- Result against all 2.7 million rows from 2021-07: median ratio 1.0012, 0.17 % scatter (was 2.22 and 6 %).
- `tests/fan_ctrl/test_calculation.py`: replaced the 3 tests that pinned the old formula with golden tests: 12 real logged minutes (`golden_flow_points.csv`, 2 per year 2021 to 2026, each within 1 % of the logged q and pinned to 1e-9), the front panel example, agreement with `tools/legacy_flow.py`, absolute-pressure and `* 1000` placement tests, zero and invalid input.
- Fallout, all found by running the suite (10 failures at first): `sim/instruments.py` feeds deg C and no longer returns None at 0 Pa; six simulation tests asserted findings about the OLD code and were rewritten (value monotonic in rpm: 27.5 at 220 to 45.2 at 440; independent of back-pressure: 39.40 and 39.42 at the same flow; PID on it settles at setpoints 29, 33, 36 and 40 where before 33 pinned the fan at 450 and 29 dropped it to 220). Site point 39.85 against the old screen's 40.33.
- Docs: regenerated `project/simulation-report.md` (`python -m sim.report`, prose in `sim/report.py` rewritten) and `project/pid-fan-report/legacy_vs_true.png`; rewrote `pid-fan-report.md` §3.5 and related lines; notes added to `hardware-overview.md` (section 7 resolved, §10.6 lookup-table grid), `process-description.md`, `simulation-walkthrough.md`, `kiln-log-data.md`, `CLAUDE.md`. Walkthrough screenshots were not retaken and still show the old legacy value (noted in the file).
- Hardware impact: none of this touches hardware; it is logic, fully tested on the dev machine. At deployment the flow value the Pi computes changes scale (about 40, was about 31), so the PID gains need retuning (TODO).
- Open: pre-2021-07 formula; PID gains and controlled variable; fallback table grid near r = 0.9995.

## 2026-12-06 - Session close: state and what is left
- State: everything is committed (`c022090` log tools and findings, `0280124` calc_pv change). Full suite 744 passed. Working tree clean.
- Data: `data/kiln_fan_cs/` (unzipped, git-ignored, with a `cache/` of parsed arrays and `ref/` holding four files copied from the VelKilnMaster repo: the DAQFactory channel table and three LabVIEW screenshots). `data/kiln_fan_cs.zip` kept. Nothing from `data/` is tracked.
- How to use the tools again: from the project root with the virtualenv active, `python -m tools.clean_logs`, `python -m tools.compare_legacy_flow`, `python -m tools.weather_vs_kiln` (do not use `python -I`, it breaks the package imports). First load of the logs takes about 1.5 minutes, later runs use the cache; delete `data/kiln_fan_cs/cache/` to force a re-parse.
- Open, in `TODO.md`: owner to confirm units and stop periods; pre-July-2021 formula; firebox temperature analysis; DAQFactory data after 2026-03-25; PID retune and controlled variable; fallback table grid near r = 0.9995; fan headroom in 2026; retake walkthrough screenshots; guard `calc_pv` input; site barometric pressure and wind logging.
- Lessons worth keeping: (1) Windows Python text mode `open()` without `encoding='utf-8'` corrupts non-ASCII text and changes line endings in this repo (several files are CRLF); edit with `encoding='utf-8', newline=''`. (2) Check a timezone claim against an independent event (PC outages) before trusting it; the first guess was wrong. (3) A mistaken finding in the simulation (non-monotonic legacy value) came from the old code, so check inputs and units before drawing conclusions about the plant.

## 2026-12-07 - Duct Studio: 3D duct model tool
- Owner asked for a three.js tool to model the exhaust duct (metal and brick parts) with 3D, top and side views, see-inside controls, face selection, sketching on faces, an in-GUI chat to Claude, and a later move to Fusion 360. Plan in `project/duct-studio-plan.md`; owner said go for the full build, a commit and a test run per stage.
- Code goes in `duct_studio/` (renamed from `duct-studio`, a hyphen cannot be imported), tests in `tests/duct_studio/`.
- Built all ten stages, one commit each, tests at each stage (full suite 954 passed at the end: 744 existing + 210 in `tests/duct_studio`). Stage commits: e137552 (0), 62503c1 (1), 30773db (2), 19763ae + 59a54c5 (3), f6ef873 (4), 32d5a07 (5), 81e3f18 (6), 57b19e5 (7), 429e0a2 (8), stage 9 commit after it.
- Design: spec in YAML, Python builds the meshes and face ids (`geometry.py`), the browser only draws (three.js 0.187 vendored, no build step). Chat bridge is a log file `state/chat.jsonl` plus `python -m duct_studio.chat watch|reply|unread`. History is snapshot files with change summaries, not git. Fusion export is a script built from the spec (parameters, extrude/loft, wall cuts, sketches on face planes); OBJ mesh as fallback because STEP needs a CAD kernel.
- Browser tests run real Chrome through Playwright (`playwright==1.65.3`, `PyYAML` added to `requirements.txt`); they skip if Chrome is missing.
- Bugs the tests caught: clicks on buttons inside a view were swallowed by OrbitControls pointer capture; Shift+S arrived as 'S'; W/S ignored while a slider had focus; `PointerEvent.detail` is 0 so double-click needed the `dblclick` event; sketch render crashed on a Group's missing geometry; a failing test was committed once (stage 3) because `tail` hid the exit code, fixed in the next commit (59a54c5).
- Placeholders: flue, fan, duct lengths and wall thicknesses in `duct_studio/model/duct.yaml` are guesses (marked). Duct 1.25 m, chimney 38.1 m and 1.524 to 0.914 m come from `sim/params.py`. The duct is drawn running through the chimney wall without a cut-out (no boolean cuts yet).
- Hardware impact: none, everything is software on the dev machine. Not verified: the Fusion script inside real Fusion (mock only).

## 2026-12-07 - Duct Studio: model emptied, prompts stored
- Owner asked to remove the placeholder model (they will describe everything from scratch) and to store their prompts cleaned up. Done: `duct_studio/model/duct.yaml` now has `parts: []` and an explanatory comment; the old made-up duct moved to `tests/duct_studio/data/sample_duct.yaml`, marked as a test fixture only (tests need some model to check geometry). Git history and `duct_studio/state/history` still hold the old version, so a restore is possible.
- Code changes so an empty model works: `spec.py` accepts `parts: []` (a missing key is still an error), `geometry.py` gives zero bounds, the page shows a "No parts yet" hint, disables Enter duct, and fits the view when the first part arrives. Found and fixed on the way: `history.diff_specs` crashed when `parts` was not a list, which would have broken the live-update stream for a broken spec.
- Prompts: `project/duct-studio-prompts.md`.
- Tests: 223 passed in `tests/duct_studio` (new `test_empty_model.py`, tests now use the sample fixture).
- Owner described the first real part in the Duct Studio chat: a brick track straight down to the floor, inside 1475 (left-right, x) by 830 (front-back, y), 2442 high. Added as `brick_track` in `duct_studio/model/duct.yaml` (rect_tube, axis -z, origin at the centre of the top opening, which is temporary). Wall 230 mm is ASSUMED (owner has no value, says it does not matter), so the outside is 1935 x 1290. Fan, motors and the tract to the turbine are not modelled yet (no measurements).
- Owner (chat): the dimensions shown and focused on must be the INSIDE ones, not the outside. Done: the dimension lines and labels now show the inside width/depth (`W (in)`, `D (in)`, `ID`); the key-dimension table lists inside sizes first, then wall, then outside sizes as reference (`outer W`...). The spec accepts `inside: [w, d]` (rect) and `bore` + `wall` (round) so the owner's measured numbers are entered directly; `brick_track` now uses `inside: [1475, 830]`. Fusion export still uses outside parameters (open question to the owner).
- Also fixed: a chat message could appear twice when two polls fetched it at once (dedupe by sequence number). Tests now never use the owner's model (own empty/sample specs); 232 passed in `tests/duct_studio`.

## 2026-12-07 - Duct Studio: millimetres, floor reference and openings (plan 2)
- Owner wanted every dimension in mm, the dimensions they expect noted, and an opening in the brick track's back wall. Plan: `project/duct-studio-plan-2-dimensions-openings.md`; one commit per stage with tests.
- A: every length shown with "mm", areas in mm2, no metres anywhere (b632cf9). B: `floor_z` in the spec, grid drawn at the floor, `bottom/top above floor` table rows (b8a8467). C: `openings:` in the spec (rectangular hole through a vertical wall of a hollow untapered rect_tube, sloping top for the draft), own faces `opening_<id>_left/right/top/bottom`, dimension lines, table rows, validation (706e5f0). D: the owner's opening in the model (3e5a755). E: Fusion export cuts the opening (symmetric extrude of the side profile); OBJ follows the geometry.
- Owner's chat message #8 corrected my first reading: heights are measured from the floor face; the opening is 950 high on the selected face (`inner_+y`) and 930 high 150 mm further in (a sloping top, "a triangle"); the other side will be described next. Model now: width 830, `height_inner` 950, `height_outer` 930, wall 150 (ASSUMED, equal to the 150 mm run), floor_z -2442.
- Checked by volume: the mesh with a hole equals the plain tube minus width x mean height x depth, for all four wall directions and both axis signs.
- Fusion openings are only checked against the mock (profile lands on the world profile; plane offset sign is verified inside the script). Opening sizes are numbers, not Fusion parameters.
- Not done / open: owner's description of the other side of the opening; one opening per wall only; Fusion export still uses outside parameters.

## 2026-12-07 - Duct Studio: the Poly scan (mesh, point cloud, cross-section area)
- Owner has a Poly scan of the duct section with the orifice plate (exports: OBJ, glTF, FBX, DAE, STL, USDZ) and asked which format to use, to import the point-cloud work from the `scarn_process` project, and to use the scan for the flue model and for the cross-section area at P1 and P2. Recommendation: GLB for the mesh, raw PLY or LAS for the point cloud, OBJ as fallback, skip FBX/DAE/USDZ. Owner said go ahead with the plan.
- Read `scarn_process` first (`mesh2pcd_gui.py`, `ply2autocad.py`, its `10_11_2026.glb`): took the surface sampling and the LAS/PTS writers into `duct_studio/pointcloud.py`; left the Qt GUI and the DXF converter behind.
- New: `duct_studio/scan.py`, `duct_studio/pointcloud.py`, `duct_studio/scan/` (`scan.yaml` tracked, data git-ignored; the GLB was copied in), `static/js/scan.js`, vendored three.js `GLTFLoader`/`PLYLoader` (+ helpers) under `static/vendor/three/`, `project/duct-studio-scan-plan.md`, `tests/duct_studio/test_scan.py` (39 tests). Edited: `server.py` (scan routes, `scan_dir` argument), `__init__.py` (sets `OPENBLAS_NUM_THREADS=1`: numpy's OpenBLAS failed to allocate memory when loading the scan on this laptop), `static/index.html`, `main.js`, `style.css` (Scan panel, small hunks), `tests/duct_studio/conftest.py` (tests use an empty scan folder), `requirements.txt` (trimesh, shapely, networkx, scipy, rtree), `duct_studio/README.md`.
- Real scan numbers: 3.21 x 1.55 x 1.54 m, 33,039 triangles, two meshes that only close together; cross-section across the duct about 0.73 to 0.77 m2 (diameter 964 to 990 mm), one outline and no hole. Open question: inside or outside surface (decides whether this is the flow area).
- Decisions: the server does all the geometry in Duct Studio millimetres (browser only draws); the GLB sent to the page is rebuilt from the converted meshes (25 MB, cached with an ETag) so there is one source of truth for placement; the point cloud is sampled from the mesh until a raw cloud is provided.
- Another Claude session (kiln-cs-60) works on plan 3 (edges) in the same tree and shares `index.html`, `main.js`, `style.css`; agreed to keep hunks small and commit with explicit paths. Nothing of mine is committed yet.
- Tests: 39 passed in `test_scan.py`. Hardware impact: none (dev machine only).

## 2026-12-07 — Replaced the Duct Studio scan with 07_12_2026.glb
- Unstaged the GLB, moved it to `duct_studio/scan/` (git-ignored), pointed `scan.yaml` at it; old `10_11_2026.glb` left in place, unused.
- Cut it across y: 0.54-1.20 m2; findings in `project/duct-studio-scan-plan.md`. Scale, inside/outside and offset still open.

## 2026-12-07 — Committed the scan; planned scan placement and P1/P2 areas
- Committed the Poly scan feature as fc0f5de (staged only the scan hunks; the other session's view-cube lines left out; 46 tests passed on an isolated checkout).
- Wrote `project/duct-studio-scan-taps-plan.md`: move the scan, mark P1 and P2, five-plane median mesh cut with a slab cross-check, wall 5 mm placeholder. Nothing built yet.

## 2026-12-08 - Duct Studio: edges, screen layout, view cube, orbit, arched tunnel
- Plan 3 (edges): edges come from the mesh (`edges.py`: ids `part/edge:faceA~faceB`, length, circle/arc/line, end points); clicking an edge selects it (Pick: both / faces / edges, hidden and cut-away edges ignored, edge ids go to the chat). E3 (edge length labels, noting a length, measure snapping) is not done.
- Plan 4 (`project/duct-studio-plan-4-layout-viewcube.md`), commits b38f2a9 (L1 fold/hide panels), c876fb5 (L2 dividers, views below), fd8f151 (L3 labels), 923ab28 (L4 orbit, double-click focus), d32d4cd (L5 view cube). New files `layout.js`/`layout.css`, `viewcube.js`, `orbit.js`; tests `test_layout.py`, `test_labels.py`, `test_viewcube.py`, `test_orbit.py`, `test_edge_picking.py`, `test_edges.py`. Full suite 384 passed.
- Owner chat #12/#14: brick tunnel 900 x 980 inside (half-circle arch radius 450, sides 530), starts 180 mm behind the opening, 12230 long; origin moved to the floor at the centre of its start face. New part kind `arch_tube` (bbad140; mesh, edges, dimensions, Fusion export with real arcs, 11 tests); data in a0f790f. Assumed: tunnel wall and floor 150 mm.
- Another Claude session works on the scan feature in the same tree; we committed with explicit paths and, for files with both our hunks, a commit built from HEAD plus only our edits (`git update-index --cacheinfo`), so neither side's half-done work was swept in.
- Lessons: the dev server does not reload Python, so restart it after code changes (the owner's old GUI was this); tests need every panel section open (conftest stores a layout); a pointer test must not grab a divider where two dividers cross.

## 2026-12-08 — Scan Studio: separate tool for the scan, P1/P2 taps and an extracted duct model
- New `scan_studio/` (port 5004): placement (drag, nudge, turn), P1/P2 markers by clicking, area at each tap (five-plane median of the mesh cut, concave-hull slab cross-check, flow area = outline shrunk by wall 5 mm), CSV report, single cut, point-cloud files, `extract.py` + `static/js/scan_model.js` (stations with fitted outlines, loft in three.js, `out/scan_model.json`).
- Removed the scan from Duct Studio (server routes, panel, main.js block, styles, README section, scan tests, vendored loaders); tiny edits to layout.js / layout.css (kiln-cs-60 files) only to drop the Scan references.
- Real scan (07_12_2026.glb): duct about 6.2 m, outer cut 1.12 to 1.17 m2 along most of it, 0.36 m2 near y = 750 (the constriction); the duct is a rounded square, so the extractor keeps simplified outlines (no rectangle / circle fit at the 97 % threshold). A convex hull overstated the outline by 4 to 10 %, so the slab check uses a concave hull.
- Tests: 103 in `tests/scan_studio`. Hardware impact: none.

## 2026-12-08 - Duct Studio: edge lengths, the track beside the tunnel (plan 3 E3, plan 5)
- Plan 3 stage E3 (fb75c63): the selected straight edge's length is drawn in mm (a transient dimension through `DimensionLayer.setTransient`), and "Note this length" in the edge card saves it as a measurement (`MeasureTool.noteEdge`). Midpoint snapping dropped: end points already snap. Full suite 387 passed.
- Owner chat #18 to #21: the same 830 x 930 hole opens into the tunnel's +x side face, not its start face. Confirmed layout: track beside the tunnel on +x, quarter turn, hole 180 mm from the tunnel start.
- Plan 5 (`project/duct-studio-plan-5-side-junction.md`): J1 (0022cfa) moved the track and floor slab, hole in the track's -x wall, tests in `test_side_junction.py`; J2 (330207d) lets an opening cut the side of an `arch_tube` (spec rules, mesh with the arch cut at the hole top, dimensions, edges, Fusion XY sketch plane; `test_arch_opening.py`); J3 adds `tunnel_side_opening` to `duct.yaml` so the tunnel is open on the +x side (hole 180 to 1010 along y, 930 high, cutting into the arch above the 530 straight part).
- Assumed (owner to confirm): the track is centred on the hole, wall 150, 830 not 840 wide, floor slab 230 thick.

## 2026-12-08 - Scan Studio: cleaning the scan; arch cap fixes (after the IDE crash)
- Ran the suite after the crash: 3 failures in the new `tests/duct_studio/test_arch_caps.py` (a wrong expected area in the test, a closed-ends check in `spec.py` that sat after the `round_tube` branch returned, a Fusion assertion on text the script does not contain) and 10 Playwright errors in `tests/scan_studio/test_gui.py` (browser start, not investigated). Fixed the three in `spec.py` and the test file; 370 Duct Studio tests passed without the GUI ones.
- Measured the real scan: 4 meshes, 437 pieces, 19,260 open edges, no degenerate triangles. New `scan_studio/clean.py` (`python -m scan_studio.clean [--use]`) and `tests/scan_studio/test_clean.py` (12 tests); README and `project/duct-studio-scan-plan.md` have a "Cleaning the scan" section. Result: 1 piece, 1,114 open edges, 99,282 triangles; tap areas unchanged within 0.1 %.
- trimesh's `filter_taubin` takes a positive `nu` and counts half-steps, so `smooth()` uses nu 0.5128 and doubles the count.
- `scan.yaml` still points at the original: the cleaned file (`07_12_2026_clean.glb`, git-ignored) has no texture, so the owner should look at it first. Not done: the Playwright errors; a larger hole limit (the smallest remaining outline has 25 edges).
- Switched `scan.yaml` to the cleaned scan, re-extracted the model (61 stations; three near-empty stations at 200 to 400 mm from the start look like the grille slot or scan fragments). Snapshot copy in `scan_studio/out/versions/2026-12-08/` (git-ignored). Owner described the metal tunnel (1060 square, 190 mm grille slot, corner strips, access opening, square to 1030 circle to 690 circle, circles offset 20 vertical / 35 horizontal; start is scan y = -3746, wall 5 mm). Wrote `project/duct-studio-scan-model-plan.md` (stages S1 to S4, open points); nothing built.

## 2026-12-08 - Scan Studio: the clean tunnel model (plan stages S1 to S4)
- Owner said go ahead (start y = -3746, wall 5 mm). Built `scan_studio/analyse.py` (S1), `tunnel.py` + `model/tunnel.yaml` (S2), `static/js/tunnel_model.js` + routes + panel (S3), `tests/scan_studio/test_tunnel.py`, `test_analyse.py` and two browser tests (S4). Results and the table of scan findings are in `project/duct-studio-scan-model-plan.md` ("Result").
- The scan supports 1060 as the outside size (area gives 1061.2), the 1030 circle at u 3300, a 23 / -14 mm centre offset between the circles, a real step back at 3860 to 3920, and a slot gap centred at 330. It conflicts with 690 for the small circle (outside 623 to 638) and is turned about 2.5 degrees about z against the tunnel (not applied).
- Assumed, to confirm: access opening (top, 600 x 600 at 5500), slot walls (top, bottom, -x), the tunnel straight and square after the throat.
- Bug found by a test: the first shell winding faced inward; fixed. Bug found by a browser test: a scan that only partly overlaps the tunnel gave a 500; the analysis now raises a readable ScanError.
- `conftest.open_page` now ignores the browser's own "Failed to load resource" console line (a refused request is shown by the page itself). The 10 Playwright errors after the crash did not come back; likely a stale Chrome.
- Scan Studio suite: 166 passed. Nothing committed. Hardware impact: none.

## 2026-12-08 - Metal tunnel: slot and hole from the scan, attached in Duct Studio
- Owner answers: the top wall has the grille slot and a circular hole for a person (look in the scan); use 690; attach in Duct Studio. Read the scan's top plate: slot = empty band across the width at u 290 to 410 (centre 355); the hole shows as a smooth dome (the scan fills holes that way) at u 2433, 79 mm off the centre line, 557 x 277 at the percentiles. Yaml now: slot in the top wall only (255 to 445), circular access hole of 450 mm at u 2440, 70 mm off centre, in the top wall. `tunnel.py` supports a circular opening; `analyse.py` has `top_plate_findings`.
- Duct Studio: `imports:` section (`spec.py` `Import`), `duct_studio/imports.py` (turn about Z and move in Python), `/shared/tunnel_model.js` route, `world.js` draws it; `duct.yaml` attaches `metal_tunnel` to the end of the brick tunnel (assumed: end face y = 12230, inside of its floor on the floor). Real model checked in Chrome: it sits at the end of the brick tunnel, hole, slot, strips and throat visible.
- Not done: selection, dimension rows and Fusion export for imports; the brick opening (900 x 980 inside) is smaller than the metal duct (1060 outside), owner to say how they meet; the hole diameter needs the owner's check.
- Hardware impact: none.
## 2026-12-08 - Corner plates, metal import, brick airlock lining
- Owner: corner plate is flat 410 wide x 190 long at 45 degrees across each corner; the part taken from the scan is metal; chat #23 to #25: close the opening between the track and the tunnel with a brick lining (airlock). Done: `tunnel.py` plates (`strips.width`), `material` on imports drawn with the model's metal (tunnel_model.js takes optional materials), `airlock` rect_tube in `duct.yaml` (152.8 long, 830 x 930 inside, wall 150 assumed). Tests added; docs updated.
- Hardware impact: none.

## 2026-12-08 - Rear corner plates, flow grille, brick flue and chimney
- Owner (chat #26, #27): second set of 190 mm plates after the circle, first 390 mm then 1630 mm; a brick flue of the same size, 9100 mm; then a brick chimney 1060 square at the base, 1000 at the top; the flow grille (5 x 5 cells of 200, 190 long, 1060 tall, 1020 long) that goes into the slot. Owner said go ahead with my defaults.
- `tunnel.yaml` / `tunnel.py`: new `rear_strips` (from_u 3850, offsets [390, 1630], 410 x 190; plates at u 4240 and 5480, matching the scan's torn patches) and `grille` (5 x 5, 200 cells, 5 mm dividers = grid exactly 1020, 1060 tall with a 20 mm bar above and below, as long as the slot). Model dict has `grille`; `tunnel_model.js` and `imports.py` draw and place it.
- `duct.yaml`: `brick_flue` (rect_tube +y, 9100, 1060 inside, wall 150, from y = 18230) and `brick_chimney` (vertical, 1060 to 1000 inside, wall 150, 38100 high = 125 ft from the old notes, centred 680 past the flue's end); centreline extended. No opening is cut where the flue arrives (tapered tubes cannot take openings).
- `test_empty_model` no longer forbids the words chimney, flue and 38100 (the owner has now given real parts). Tests: new `test_flue_chimney.py`, rear plate and grille tests in `test_tunnel.py`; full suite 1333 passed.
- Assumed, to confirm: reference u 3850 for the 390 / 1630; 1060 taken as inside size for flue and chimney; wall 150; chimney height 38.1 m (docs also say 120 ft); grille centred on the centre line with 5 mm dividers. Hardware impact: none.
- Chat #28: the owner wanted the flue to have the same semicircle-on-box profile as the brick tunnel, not a 1060 square. `brick_flue` is now an arch_tube, 900 x 980 inside, wall 150, floor level; centreline follows z 470. Test added.
- Chat #29: plotted the cross-section at each tap (`scan_studio/out/tap_sections.png`): P1 outer 943,620 / flow 925,898 mm2 at scan y -569, P2 outer 317,702 / flow 307,111 mm2 at y -70 (planes differ 7.8 % / 10.5 %, the P2 slab check is unusable: almost no points). Marked P1 and P2 in Duct Studio: `tunnel.tap_markers` moves the saved taps into the tunnel frame (u 3177 and 3676), `imports.py` places them, `world.js` draws a dot, a ring round the section and a label. Tests added.
- Chat #30: the service (access) hole in the metal duct is closed but kept marked: `access.closed: true` in `tunnel.yaml` leaves the top wall whole and adds a green lid (`tunnel.cover_boxes`, 40 mm wider than the hole all round, one wall thick, on the outside) with a "SERVICE HATCH" label (`tunnel_model.js`, both studios). The lid has its own colour, whatever the metal material. `closed: false` brings the open hole back. Tests added.

## 2026-12-08 - Fusion 360 export of the metal duct (branch duct-fusion-metal)
- Owner: start with the Fusion work, as a multi-commit plan, and execute. Plan: `project/duct-studio-fusion-plan.md`.
- New `duct_studio/fusion_metal.py`; `fusion_template.py` builds the shell (throat, grille slot), grille, corner plates, access cover and P1 / P2 circles; `imports.py` gives the placement to both the viewer and the export.
- Fixed a likely fault: components are now created already in place instead of being moved afterwards (a parametric design can drop such a move). Not seen in real Fusion, only reasoned.
- Owner on tap areas: P1 from the scan; the scan at P2 is not good, so refine it or use the 690 mm circle. Recorded for the flow simulation; `calc_pv` unchanged.
- The tests check the geometry against the viewer's and the Fusion calls against a mock.
- Real Fusion run through the owner's Fusion MCP server (127.0.0.1:27182), into a new unsaved design: all 11 components built, 177 timeline items none unhealthy, 30 dimensions driven by the 25 user parameters. README says how to connect Claude to it.
- A `DuctStudio` script was also put in Fusion's Scripts folder (outside the repository).

## 2026-12-08 - Local copy of the PLC / HMI / fan learning artifact
- Copied the artifact "Kiln PLC and HMI Prep" (version 1796631545-27fd) to `learning/kiln-prep/` (`index.html` and 59 images); open `index.html` in a browser.
- `learning/` is git-ignored (owner agreed): the pages show Bleier, Omron and Weintek page images and the GitHub repo is public.
- No PDF to add: all project PDFs were already tracked and on `origin/main`.

## 2026-12-08 - Common sensor ranges and backup values for the PLC flow table
- Took ranges of P1, P2, P1 - P2 and T from the LabVIEW logs (2021-07 on, running rows, 10-minute medians). No project code changed; the analysis script was temporary.
- Chose a table over P1 - P2 and T as two 1-D tables (12 + 4 points), `Q = H x G`, piecewise linear. Replay on logged minutes: 0.25 % worst against the formula (calculation only, sensor error not included).
- Added `project/hardware-overview.md` §10.6.1 (marked proposed; older P2/P1 text kept) and a TODO item. Not programmed or tested on the PLC.

## 2026-12-08 - The flow element is a venturi-type nozzle, not an orifice plate
- Owner: there is no plate; the narrowed metal duct itself is the restriction, a non-standard venturi-type nozzle.
- Documents corrected (CLAUDE.md, hardware-overview with a new §2.1, process-description, connection-diagram, test plan, scan plans); simulation documents carry a note because `sim/` still models an orifice plate. Dated log entries left as written.
- Also fixed two statements in connection-diagram that still put the flow element before the fan.
- Not changed: `calc_pv`, its constants, the simulation, the sim pages and the config descriptions.

## 2026-12-09 - Branch tidy-up
- Merged pull request #6. Deleted the merged branches `docs-venturi-nozzle`, `duct-fusion-metal` and, on the owner's choice, `showcase` (local and GitHub). `host` stays as the publishing branch, now fed by a pull request from `main`.
- Updated the publishing guide, README, CLAUDE.md, the workflow comment, TODO and the one test that named `showcase`. The site itself was not republished.

## 2026-12-09 — Cover part 2 scan (data/Part 1.glb): cleaned, first geometry extraction
- Unstaged `data/Part 1.glb` (60 MB, was staged by mistake) and added `*.glb` to `data/.gitignore`.
- Copied it to `scan_studio/scan/part1/` (own folder + `scan.yaml`, git-ignored) so the duct scan config is untouched.
- `scan_studio.clean` ran out of memory (embedded textures copied by `dump()`, then the edge-set statistics; Windows commit memory was ~0.8 GB free). Ran its steps (weld 1 mm, debris 1 %, holes <=24 edges, Taubin x5) one by one from a scratchpad script instead: 1,256,783 -> 1,194,726 triangles; far specks at X~1850 mm removed. Output `part1_clean.glb` (21 MB).
- Extraction (`scan_studio/out/part1_model.json`, git-ignored): two parallel plates 619 mm apart (z -295 / +324), outlines of ~10 corners each, overall 1821 x 1529 x 1091 mm in the part frame. Looks like a triangular-plate hood with diagonal ribs and a round feature; NOT yet interpreted or turned into a model.
- Open: smoothing moved the top ~20 mm (spike near the apex, check); no cleaner fix for the memory issue yet (the cleaner needs a lighter path for scans this size).

## 2026-12-09 - PID on the Pi, PLC PID plus lookup table as fallback: memory map
- Owner decision: PID runs on the Pi; if the Pi fails the PLC takes over the PID on the lookup-table flow. Supersedes the 2026-12-03 fallback order (manual RPM first).
- Added `project/plc-memory-map.md`: Pi-written block (heartbeat, status, command, RPM request, flows, setpoint), PLC-written block (demanded RPM, status bits, table flow, drive status, counts copy), parameters, table area, Pi-side and PLC-side rules, open items. All D addresses are provisional placeholders.
- Updated `network-and-control-decisions.md` (D2.7, Q-P0, Q-P5), `hardware-overview.md` (decision 15, 15a, section 10.9 note, open question) and `connection-diagram.md` section 10 (marked superseded). Sections 10.4 to 10.6 of the hardware overview still describe the older design; a note says where they are superseded.
- No code changed. Open: real addresses need the `.cxp`; setpoint owner, takeover step, safe RPM, timeouts, RPM unit, ST support on the CP2E in CX-Programmer 9.81.


## 2026-12-11 - Thermocouple wiring in the connection diagram
- Committed the new vendor manuals in `docs/Kiln CS Fan PID/`.
- Read the TxRail-USB manual (section 6.2, Fig. 12, 16, 18): a thermocouple goes to TxRail 3 (+) / 4 (-), and the 4-20 mA loop goes to the AD041 current input (V IN and I IN linked).
- Added `project/connection-diagram.md` 3.5.1, one open-items line and the source note. Open: thermocouple type, range, replace or add to the RTD.

## 2026-12-12 - P1 and P2 current-loop wiring in the connection diagram
- Added a per-channel wiring block to `project/connection-diagram.md` 3.4: P1 on IN1 and P2 on IN2, 24 V to the transmitter +, transmitter - to I INx linked to V INx, COMx to 0 V; notes on the shared supply, loop load and range code `10`.
- Updated the open-items line and the 3.2 note. Open: the GEMS datasheet (2-wire or not, minimum supply voltage).

## 2026-12-12 - PLC to drive: speed pulse, start/stop and fault in the connection diagram
- Owner decision: speed goes from CIO 100.00 as a pulse train into drive DI5 (frequency input, 0-16 kHz); start/stop from one PLC output into DI1 (Stop 0 / Start 1, 20.03); drive fault (RO3, Fault -1) into one PLC input. RS-485 Modbus from the HMI stays; this is an extra path.
- `project/connection-diagram.md`: new section 6.4 (wiring, notes, drive parameters), links L5 updated and L11, L12 added, terminal table rows 13, 17 and 25-27, block diagram labels, section 6.3 marked as chosen, section 8 items 23-26, checklist lines.
- Open: DI1 is shared with the hardwired Run/Stop switch (item 23), two speed sources pulse vs Modbus (item 24), RPM to pulse-frequency table (item 25), PLC-stop behaviour (item 26), free PLC output and input addresses, group 11 parameter numbers to confirm in the firmware manual, RO3 terminal order. No code changed.

## 2026-12-12 - PLC exploration findings into the project docs; learner artifact checked
- Owner pasted the summary of a Claude chat that explored CX-Programmer 9.81 and EasyBuilder Pro offline. The full record is already in `project/plc-explore-findings.md` (143 lines, 29 screenshots, written 2026-12-09); not copied again.
- `project/plc-memory-map.md`: new section 9 with the findings (ST only in function blocks, CPU types E and S only so no N30, D range by CPU type, PIDAT 41-word block and no bumpless start, no FDIV, FINS/TCP defaults); open items in section 7 updated (D1000-D2100 invalid on CP2E-E, takeover step confirmed, ST question closed).
- `project/hardware-overview.md`: one row in the read-status table pointing to the findings.
- Learner artifacts: the web page "Kiln PLC and HMI Prep" is identical to `learning/kiln-prep/` (index.html checksum matches, images spot-checked), so no change. The Docs artifact "Kiln controls prep: PLC and HMI" holds only a title, nothing to copy. Neither artifact was changed.
- Still missing: the chats on drive and motor setup, and on learning PLC (not pasted yet).
- Moved the findings file to `project/plc-explore-findings.md` so it is tracked; the 29 screenshots stay in the git-ignored `learning/plc-explore/`. References in the memory map, hardware overview and this log updated.

## 2026-12-12 - Nozzle flow from geometry: analysis script, WSL Ubuntu and OpenFOAM 12
- Owner asked whether geometry gives the flow formula for the non-standard venturi-type nozzle, then asked for a CFD install (WSL Ubuntu, OpenFOAM) and an analysis script, using both throat values.
- Answer: the legacy `calc_pv` is the compressible isentropic nozzle equation as a volumetric flow at inlet conditions, without the approach factor E (absorbed in the fitted `c`). Geometry fixes A1, A2, beta and E; the discharge coefficient C needs CFD or a reference measurement.
- New `tools/nozzle_analysis.py`: inside flow areas at the P1 / P2 taps (P1 at u = 3177 mm is in the contraction, P2 at 3676 mm in the throat) for the owner's 690 mm outline and the scan's 622.6 mm outline, the ideal flow, and the lumped factor K = q_logged / Q_ideal for the 12 golden rows. K = 11.8 (690) and 15.0 (622.6), flat to 0.3 %: the logs cannot separate a unit factor from C. Gas assumed k = 1.4, M = 29.5 g/mol (ASSUMED). `calc_pv` untouched.
- New `tests/tools/test_nozzle_analysis.py` (20 tests; they pass their own taps because `scan_studio/scan/taps.yaml` and `scan_studio/out/` are git-ignored). `tests/tools` and `tests/fan_ctrl`: 279 passed.
- Installed Ubuntu 24.04 under WSL 2 and OpenFOAM 12 from the OpenFOAM Foundation apt repo (Ubuntu's own package is v1912); verified with the pitzDaily tutorial. Details in new `project/nozzle-cfd.md`.
- `TODO.md` updated. Not done: the CFD case itself (stage 3), waiting for the owner's review. Full suite (browser tests) not run this session.

## 2026-12-12 - Connection diagram: ambient sensor and kiosk monitor removed, fault and start/stop ports chosen
- Owner: there is no ambient temperature sensor input, and the kiosk monitor idea is dropped for now.
- `project/connection-diagram.md`: ambient T removed (block diagram, L1, channel plan IN4 now spare, PLC words CIO 2-4, cable count three pairs, open items, draft memory map). L8 (Pi HDMI to monitor) and the HDMI link in the block diagram removed; section 4 wording changed from "kiosk monitor" to "local monitor".
- Ports chosen: drive fault (RO3) into PLC input CIO 0.10 (0.00-0.07 are high-speed counter and interrupt inputs, so a plain input above them); start/stop from PLC output CIO 100.02 into drive DI1. Both marked [V]: must be confirmed unused in the PLC program.
- Same cleanup in the other docs: `.claude/CLAUDE.md`, `hardware-overview.md`, `network-and-control-decisions.md`, `plc-memory-map.md` (copy now D1106-08, three words, CIO 2-4), `process-description.md`, `implementation-plan.md` (note only; the old kiosk phases stay as history), `sim/static/about.html`, `TODO.md` (old items marked dropped, not deleted).
- Left alone on purpose: weather and ambient temperature in the simulation and `tools/weather_vs_kiln.py` (physical weather, not a sensor), and the earlier log entries.

## 2026-12-12 - Nozzle CFD stage 3 plan drafted
- Committed stages 1 and 2 as 23fabc2 (staged only my hunks; another edit session's ambient-sensor cleanup stays uncommitted).
- New `project/nozzle-cfd-plan.md` (draft, nothing built): validation on a standard nozzle, geometry builder for the flow domain, axisymmetric then full 3D steady RANS runs (OpenFOAM 12, k-omega SST) for both throat values, features and sensitivity, files to add under `cfd/` and `tests/cfd/`, risks, and six owner decisions. `TODO.md` item points to it.

## 2026-12-12 - Owner decisions for the nozzle CFD; 690 mm is the inside diameter
- Owner: 690 mm is the INSIDE throat diameter; flow treated as incompressible; gas temperature from the old logs; clean tunnel first; all CPU cores allowed; GPU/NPU use to be checked; validation case undecided.
- Old logs (3.16 million running minutes, 2020 to 2026): exhaust temperature median 139 degC (5 to 95 %: 123 to 156), P1 - P2 median 27 Pa (19 to 42).
- Hardware: NVIDIA RTX 1000 Ada (visible in WSL), Intel Arc and an Intel AI Boost NPU. OpenFOAM 12 is CPU-only, so CPU cores only.
- `tools/nozzle_analysis.py` and its tests now treat 690 mm as inside (outline 700 mm): A2 0.374 m2, beta 0.648, E 1.102, K 11.40. Tests 21 passed. `tunnel.yaml` not changed (it would change the Duct Studio model).
- Docs updated: `project/nozzle-cfd.md` table and text, `project/nozzle-cfd-plan.md` section 7 (answers), `TODO.md`.

## 2026-12-12 - Nozzle CFD stage 3 built and run
- Owner's go-ahead for stage 3. Built `cfd/` (geometry builder for the inside flow domain, wedge and snappyHexMesh case writers, WSL runner, post-processing, `run_case` CLI with `collect`) and `tests/cfd` (45 tests, none needs WSL). Defaults used for the two open questions: uniform inlet, validation case kept.
- Runs (OpenFOAM 12, steady incompressible RANS, k-omega SST, 12 cores, about 30 min per 1M-cell case): validation Venturi C 0.977 to 0.981 against published 0.995 (-1.4 to -1.8 %, reference values from memory); equivalent round nozzle C 0.749; full 3D clean tunnel C 0.722 (ring 0.727) at three flows, flat; with plates and grille 0.719; mesh 60 mm 0.713, 40 mm 0.722.
- Main finding: the P2 tap (scan u = 3676 mm) sits at the wall-pressure minimum right behind the throat entrance, so C moves about 10 % for a 25 mm move of the tap (0.71 at 3675, 0.85 at 3700, about 0.89 at 3750). Legacy `a2` equals the 690 mm throat area to 0.6 % and legacy `c` = 0.7 is close to the CFD C; the logged flow is 15.8 times the true flow in m3/s.
- Mesh sensitivity at 3.2 m3/s: 80 mm 0.738, 60 mm 0.713, 50 mm 0.713, 40 mm 0.722 (0.24 to 1.0 million cells), about +-1.5 %. Three 30 mm attempts (2.4 million cells) ended when the WSL VM shut down during snappyHexMesh's snap stage (peak memory about 4 GB, no OpenFOAM error, cause unknown); not retried.
- Not done: inlet-profile test, other turbulence model or transient run, rounded-throat variant, service hole open. `calc_pv` untouched. Results in `project/nozzle-cfd-results.md`; `TODO.md` updated.

## 2026-12-12 - CFD summary with figures; legacy against geometry-based formula
- Owner asked for a clear, detailed CFD summary with images and graphs, and for a lookup table, side-by-side code and plotted Q for the geometry-based formula.
- Cut seven planes (two mid-planes, five cross-sections) out of the finished 3 m3/s case with `foamPostProcess cutPlaneSurface` (`cfd.wsl.sample_case`), read them (`cfd/fields.py`) and drew six figures (`cfd/figures.py` to `project/cfd-figures/`): geometry, flow field, cross-sections, wall pressure and tap sensitivity, convergence, results. Written up in `project/nozzle-cfd-summary.md`.
- Finding from the cross-sections: at the P2 section the wall pressure is about -34 Pa against -2 Pa in the core, which is why C depends so strongly on the P2 tap position.
- `tools/flow_compare.py`: the geometry-based formula, tables over P1 - P2 and T in the PLC layout (12 + 4 points), error replay on 3.16 million logged minutes, two plots. Legacy / geometry is 15.82 on every minute; the new table is the existing backup table divided by 15.82 (same G). Written up in `project/flow-formula-comparison.md`. Nothing in `fan-ctrl/` changed.
- Plots follow the dataviz rules (no dual axes, one blue, orange, aqua palette); the first versions of the comparison plots used twin axes and were redrawn.
- Corrected the 30 mm mesh attempts to three failures in the results, plan and this log. 227 tests pass in `tests/cfd` and `tests/tools` (15 new: plane reader, sampling script, residual parser, flow formula and tables).

## 2026-12-12 - Start/stop switch in series between PLC and drive; PR rule
- Owner: wants a start/stop switch between the PLC and the VFD (E-stop on STO already exists); it replaces the old direct Run/Stop switch; no extra PLC input for the switch state.
- `project/connection-diagram.md`: new section 6.1 (normally open contact in series between CIO 100.02 and DI1, runs only while the output is ON and the switch is closed, not a safety function); L6 and L11 rewritten; block diagram, terminal table, 6.4 picture and table, item 23 marked resolved, checklist updated. Also `hardware-overview.md`, `network-and-control-decisions.md`, `TODO.md`.
- Desktop image `kiln-connection-diagram.png` redrawn with the series switch (old Run/Stop box removed).
- New rule 1 in `.claude/CLAUDE.md` Development Rules: Claude handles pull requests to the end (push, open, merge, update local main, delete the branch locally and on the remote), keeping unrelated local commits safe. Worked in a separate git worktree because another session had uncommitted edits in the main folder.
- Open: switch contact type, rating and mounting.

## 2026-12-12 - Start/stop switch removed again: PLC output direct to DI1
- Owner: no switch at all. The series start/stop switch added earlier today is removed; the old direct Run/Stop switch stays removed. CIO 100.02 drives DI1 directly; the only hardwired stop is the E-stop on STO.
- `project/connection-diagram.md`: 6.1 rewritten (direct, no switch), L6 removed, L11 and the block diagram, terminal table, 6.4 picture and table, item 23 and the checklist updated. New open item: the HMI screen needs a stop button. Same wording fixed in `hardware-overview.md`, `network-and-control-decisions.md`, `TODO.md` and `.claude/CLAUDE.md`.
- Desktop image `kiln-connection-diagram.png` redrawn without the switch.

## 2026-12-12 - HMI stop button added to the HMI checklist
- Moved the "HMI screen has a stop button" item in `project/connection-diagram.md` from the Drive group to the HMI group of the open-items checklist, with the reason (no hardwired start/stop switch, so the HMI stop and the E-stop are the only stops).

## 2026-12-12 - Real PLC terminal names and commons from the CP2E manual
- Read W613 (hardware manual) sections 3-1-2, 3-1-3 and appendix A-2-1 (PDF pages 75, 76 and 280, viewed as page images). Terminals on the CP2E-N30DT1-D: fault input CIO 0.10 is bottom-row input terminal `10`; start/stop output CIO 100.02 is top-row output terminal `02`; one input `COM`; five output `COM` terminals.
- Finding: the DT1 model sources current, so each output `COM` is `COM(+)` and needs +24 V fed in. The earlier notes only joined 0 V to the drive DGND; that was incomplete. The DC N-type has no 24 V service output.
- `project/connection-diagram.md`: terminal names in L5, L11, L12, 6.1, 6.3 and 6.4; new 6.5 (terminals and commons, wiring table); new pitfall 27; checklist items. `TODO.md` updated.
- Open: which `COM` serves 100.00, 100.02 and the CIO 101 outputs was read from a drawing, so it is marked to verify on the unit; panel 24 V supply source and capacity.
- Desktop image `kiln-connection-diagram.png` redrawn with the terminal names and the 24 V feeds.

## 2026-12-12 - Commons drawn as real connections (panel 24 V supply)
- Owner: show the input and output commons as connections. Source of the 24 V: the panel supply (not the drive's X2:10).
- Desktop image `kiln-connection-diagram.png`: new "Panel 24 V supply" box with wires from +24 V to the two output `COM(+)` terminals (for `00` and `02`, mapping still to verify on the unit) and to the drive RO3 common, and from 0 V to the PLC input `COM` and to the drive DGND. The free-text notes it replaces were removed.
- `project/connection-diagram.md` 6.4: the text picture lists the same five connections.

## 2026-12-12 — Connection diagram redrawn with the real terminal layouts
- Redrew the connection diagram as vector art with the four devices laid out like the manuals: CP2E-N30DT1-D input and output blocks (W613), CP1W-AD041 terminal rows (W471), ACS560 control terminals X5, X2/X3, X6-X8, X4 (hardware manual) and the cMT3072XH CON A D-sub (installation sheet).
- Editable source is now in the repo: `project/connection-diagram.svg`; the PNG on the Desktop is a render of it. No manual page images were copied (public repo).
- Found in the drive manual that RO3 is 25 RO3C, 26 RO3A, 27 RO3B: corrected the fault wiring to 25 common (+24 V) and 27 (normally open, A/B naming still to verify) to PLC input `10`.

## 2026-12-12 — Sensor field wiring, 80 ft armoured cable
- Owner: two panels (probe panel with TxRail + Pt100 + P1/P2; control panel with everything else), one armoured cable with 4 twisted pairs, about 80 ft. Pt100 is 3-wire.
- Added `connection-diagram.md` §3.7 (pair plan, shield and armour rules, 80 ft voltage-drop check) and the drawing `project/sensor-wiring.svg`; note in `hardware-overview.md`; cable count row in §3.6 updated.
- Open (**[V]**): GEMS wiring type and terminals, its minimum supply voltage, Pt100 vs Pt1000, TxRail programmed range, core colours.

## 2026-12-12 — Probe panel added to the main connection diagram
- `project/connection-diagram.svg` now shows the sensors as a probe panel reached by the 80 ft armoured 4-pair cable (T duct is the TxRail with its Pt100); Desktop PNG re-rendered. Details stay in `sensor-wiring.svg`.

## 2026-12-12 - TxRail-USB not detected by the laptop; loop-current check prepared
- Owner connected the TxRail-USB to the laptop; SigNow does not see it. I first named the wrong software (NXperience); the right tools are SigNow and TxConfig II (Novus). Owner installed SigNow (`C:\Program Files (x86)\SigNow`).
- Scanned USB with `Get-PnpDevice` four times (plugged in, new cable, direct to the laptop, other port): no new device, no unknown device, no error, no serial port, no USB log errors. The CP210x driver is already in the driver store. Conclusion: not a driver or laptop problem; cable (charge-only), the unit's USB socket or interface.
- Declined to write a driver or script: nothing enumerates, and the configuration protocol is not public.
- Prepared a loop-current check that needs no USB (expected mA, V and AD041 counts for 0-250 C, bench steps, fault readings). New `project/txrail-usb-troubleshooting.md`; pointer added in `connection-diagram.md` 3.5; `TODO.md` updated.
- Not done: second-PC test, cable test and bench check (owner). The installers sit untracked in `docs/Kiln CS Fan PID/signowsetupv11900/` and `txrail-usb.criptografado_v200/` and were not committed (binaries, vendor files).
- Written in a separate worktree off `main` because the main folder holds uncommitted nozzle-CFD work from another session; nothing pushed.

## 2026-12-14 - PWM port on the CP2E checked; docs and diagram corrected
- Owner asked which PLC instruction feeds PWM to the drive through CIO 100.00. Extracted text from W483 and W614 (`docs/Kiln CS Fan PID/`) and read the PWM(891) page and the pulse/PWM terminal tables.
- Finding: PWM exists only on CIO 100.01 (PWM output 0, port `#1000`; `#1100` for 1 Hz steps), which is also pulse output 1's terminal. CIO 100.00 can only carry a pulse train (`SPED`/`ACC`/`PLS2`). The chosen design (pulse train into DI5) is unchanged and valid.
- Earlier chat answer wrongly said "sink" outputs; the DT1 model is sourcing (PNP), as the docs already say.
- Files changed: `project/connection-diagram.md` (§6.3 note and table row, ASCII drawings, program checklist), `project/connection-diagram.svg` (DI5 label "pulse train"), `project/hardware-overview.md` (§12.3, the speed-path bullet, §12.9 item marked done), `TODO.md`, this log.
- Re-rendered the SVG with Chrome (Playwright, 2x) over `~/Desktop/kiln-connection-diagram.png`; `kiln-sensor-wiring.png` is unaffected and was left alone.
- Not done: no commit made; the main folder also holds untracked installer folders from another session.
- Added "Drive-side parameters for the DI5 frequency input" to `project/connection-diagram.md` §6.3 (11.21, 11.38-11.45, 28.11 / 22.11, 19.11 / 20.01) from the ACS560 firmware manual; trimmed the two overlapping rows in §6.4. DI5 reads pulse frequency only, not duty. Open: manual says "Frequency input" uses 11.38 not 11.39, to check on the drive; 99.04 control mode to read on the unit.

## 2026-12-18 - ADAM-4561 test script and plan for collecting room temperatures on the Pi
- Owner wants the Pi, not the PC, to collect the kiln-room temperatures from the two ADAM-4561 USB to RS-485 converters. Read the old Go gateway in the private `smtwkla/VelKilnMaster` repo (`gateway/poller.go`, `config.go`, `config.yaml`) with `gh` (read-only): two Modbus RTU buses (east COM3 slaves 1-30 and 61, west COM4 slaves 31-60), 9600 8E1, function 3, address 128 (256 for slaves 25 and 46), values above 1500 C are open thermocouples.
- Created `tools/adam4561/` (`config.yaml` copied from the old config, `scan_test.py` with stages detect / open / one / full, `99-kiln-adam.rules` udev template, `__init__.py`), `tests/tools/test_adam4561_scan_test.py` (23 tests, simulated Modbus device, all pass), `project/adam4561-pi-test-plan.md` (stages, Pi setup, results table). Added `pymodbus==3.16.3` and `pyserial==3.5` to `requirements.txt` and installed them in `.venv`.
- Script is read-only (config rejects any function code except 3 and 4). Ran `--stage detect` on the laptop: no converters plugged in here, so it fails as expected (exit 1).
- Not done: nothing run on the Pi or on the real converters. The USB chip and Linux driver for the ADAM-4561 are not confirmed; the plan says to read them off `lsusb`/`dmesg`. The Go-to-Python port is only outlined (plan section 5). Not committed.

## 2026-12-19 — Replace the TxRail-USB with the Selec PID500-U-C-1 in the docs and diagrams
- Owner stated the temperature chain is now a Selec PID500-U-C-1 (3-wire Pt100, converter only, 4-20 mA retransmission to the PLC) and the Novus TxRail is no longer used. Committed the new manuals first (`1d4de70`, `4d23f1b`).
- Read `docs/PID500-U_Operating_Manual.pdf` (extracted text and rendered pages): RTD on terminals 14/13/12, active current output on 8 (+) / 9 (-), supply 90-270 V AC/DC on 1/2, max load 500 ohm, retransmission needs main output = Relay 2 and `A-LO`/`A-HI`/`S.ERR`. The manual text says "terminals 4 and 5" for the analog output, which contradicts its drawings; kept 8/9 and flagged it for a meter check.
- Rewrote `project/connection-diagram.md` §3.5 (the thermocouple §3.5.1 is dropped), §3.6, §3.7, §7, §8 (failed Pt100 reads the `S.ERR` level, not `8000`; mains loss reads `8000`), the open-items checklist and the document list. Redrew `connection-diagram.svg` (T duct box, wires, notes) and `sensor-wiring.svg` (PID500 box, pair 3 now signal + 0 V, mains terminals).
- Updated `hardware-overview.md` (§11.1 and mentions), `data-and-comms-test-plan.md` §4 (bench procedure without USB software), `network-and-control-decisions.md`, `plc-memory-map.md`, `.claude/CLAUDE.md`; marked `txrail-usb-troubleshooting.md` obsolete.
- Assumed (flagged [V]): PID500 sits in the probe panel with its own fused mains feed; span 0-250 degC unchanged. Used a local pypdf/pymupdf install in `.venv` to read the PDFs (`requirements.txt` already had unrelated changes; not touched by this work beyond what was there).
- Not committed: the owner asked only for the manuals to be committed.

## 2026-12-19 — First run of the ADAM-4561 scan test on the Pi
- Reached the Pi at 192.168.100.20 over the USB-Ethernet adapter (`tools/pi_ssh.py --host`); `KILNpi.local` does not resolve from the laptop. Pi clock is wrong (shows 2026-12-04).
- Both ADAM-4561 converters show as Silicon Labs CP2103 (USB 10c4:ea60, in-kernel `cp210x` driver; no vendor driver needed). Serial numbers: IAA5912576 (ttyUSB1, answers the east meters 1-14) and IAA5912547 (ttyUSB0, west: meters 31, 32, 39, 40 answer; 31 reads 2215, over the open-thermocouple limit). Slave 61 on east reads 65534 (open). They do not describe themselves as ADAM, so the script's `detect` stage fails its ADAM-name check; the check should be relaxed or use the serial numbers.
- Pi has no internet and no pyserial/pymodbus: copied the laptop's pure-Python copies to `~/adam-test` on the Pi and ran from there (nothing installed system-wide; remove with `rm -rf ~/adam-test`). Added `pymodbus==3.16.3` and `pyserial==3.5` to `requirements.txt`.
- Only reads were sent. Many "no reply" slaves are unreliable: pymodbus closes the port after consecutive misses, so retest them one at a time.
- Not done: udev rule not filled or installed, east/west assignment not confirmed by the owner, libraries not set up in a Pi virtualenv.

## 2026-12-19 — Document the ADAM-4561 driver
- Wrote the driver and first-run results into `project/adam4561-pi-test-plan.md` section 6: stock `cp210x` kernel module (CP2103 chip, 10c4:ea60), no vendor driver; Modbus RTU through `pymodbus` 3.16.3 over `pyserial` 3.5.
- Owner confirmed many meters are simply not connected yet, so the silent slaves are expected; no retest now.

## 2026-12-19 — Build the Python kiln gateway (replaces the Go gateway)
- Owner asked for the whole Go gateway (VelKilnMaster `gateway/`) rebuilt in Python in `gateway/`, in stages, tests and a commit after each, final test on the Pi. Plan: 1 config and store, 2 serial pollers, 3 LabJack, 4 Modbus TCP server, 5 pusher, 6 runner, 7 Pi deployment. Owner did not answer the open questions, so all parts are built; push is off while its URL is empty, LabJacks are disabled in the shipped config (plant network not reachable from the Pi), SQLite history is not built.
- Stage 1: `gateway/config.py` (YAML to dataclasses, same keys as the Go file, read-only function codes only, duplicate point check, API key from `KILN_GATEWAY_API_KEY`), `gateway/store.py` (thread-safe latest reading per point), `gateway/config.yaml` (Go values; serial ports use `/dev/serial/by-id/...` so no udev rule is needed), `tests/gateway/test_config_store.py` (38 tests).
- Stage 2: `gateway/rtu.py` (the meter read, moved out of `tools/adam4561/scan_test.py`, which now imports it: one copy), `gateway/serial_poller.py` (one thread per bus, stagger between meters, reconnect after pymodbus closes the port, error per point, an over-1500 reading is stored as an error "open thermocouple", loop survives any exception), `gateway/sim.py` (simulated bus), `tests/gateway/test_serial_poller.py` (10 tests). The 23 old scan tests still pass.
- Stage 3: `gateway/labjack_poller.py` (Modbus TCP, unit id 0, connection opened per scan, two registers decoded as big-endian float32, NaN/Inf rejected, rounded to 1 decimal, one bad channel does not stop the others), `SimulatedLabJack` in `gateway/sim.py`, `tests/gateway/test_labjack_poller.py` (13 tests). Not tried on a real LabJack: the plant network is not reachable from the Pi.
- Stage 4: `gateway/tcp_server.py` (read-only Modbus TCP server for DaqFactory: function 3 only, register N = point N of `all_points()`, 0 for failed or never-read points, exceptions 1/2/3, unit id echoed, garbage ignored, bad length drops only that client), `tests/gateway/test_tcp_server.py` (20 tests, including a real pymodbus client on localhost). Port is `1502` in the shipped config (the Go gateway used 502, which needs root): owner to decide before DaqFactory is pointed at the Pi. Register order east, west, LabJack is my assumption: the Go `buildPointList` was not found in the files I read, so check it against DaqFactory's channel table.
- Stage 5: `gateway/pusher.py` (JSON `{scan_time, readings:[{point, temp_c|null}]}` in point order, `Authorization: Bearer <key>`, only HTTP 200 counts as pushed, errors logged and not raised, off when `push.url` is empty; stdlib `urllib`, no new dependency), `tests/gateway/test_pusher.py` (10 tests against a local HTTP server). The real VelKilnMaster URL and key are the owner's to supply (`KILN_GATEWAY_API_KEY`); the Pi has no internet today, so the push cannot be tried end to end.
- Stage 6: `gateway/runner.py` + `gateway/__main__.py` (`python -m gateway [--config F] [--simulate] [--once] [--check]`): builds all parts from one config, threads per bus / LabJack / push, status line every 60 s, SIGINT/SIGTERM clean stop (pauses are interruptible), Modbus TCP bind failure is logged and the rest keeps running, `--once` prints a table of every point (exit 1 if none readable), simulation mode with fast timing. `tests/gateway/test_runner.py` (10 tests, including a full simulated run with a real TCP client and a local push receiver).
- Stage 7 (Pi): made `~/kiln-gateway/.venv` on the Pi (the Pi has no internet: restarted my temporary laptop proxy tunnel over SSH just for `pip install pymodbus==3.16.3 pyserial==3.5 PyYAML`, then stopped it), copied `gateway/`, installed and enabled `kiln-gateway.service` (`gateway/kiln-gateway.service`, user admin, group dialout, Restart=always). Hardware impact: only reads on the two RS-485 buses; the fan, PLC and `fan-ctrl` are untouched.
- Pi results: `--once` read east 1-14 and west 32, 39, 40 (same as the earlier scan test); service started, listens on 1502, a pymodbus client on the laptop read all 73 registers and a write and an out-of-range read were refused. Found and fixed: pymodbus logged an ERROR per silent meter, now silenced unless `logging.level: debug`. Open: the east bus alternates between 14 and 11 replies (meters 3, 6, 7 drop out in some scans; west is steady at 3); not explained, try a longer timeout or more retries.
- Not done: LabJacks (plant network not reachable from the Pi), the real push (no URL, no key, no internet on the Pi), udev rule (not needed: `/dev/serial/by-id` names are used), SQLite history, DaqFactory register-order check.

## 2026-12-19 — Switch to the Go gateway on the Pi, keep the Python one
- Owner decided to use the Go gateway; Python kept but unused. Tested the Python code again first: 131 tests pass, a simulated full run works, the Python service on the Pi was healthy (east 13 to 14 of 15 wired meters per scan).
- Installed a Go toolchain on the laptop without admin rights: `~/sdk/go1.26.12` (my first download was a 75-byte HTML redirect page and the checksum check caught it; redone with `-L`, sha256 matches go.dev).
- Imported `smtwkla/VelKilnMaster` `gateway/*.go` into `gateway-go/` as one unchanged commit (`da67daa`), then changed it for the Pi in separate commits so the diff is reviewable: optional `push.url` (the original refused to start with it empty), `enabled` per LabJack, API key from `KILN_GATEWAY_API_KEY`, clamped `GetTempU16` (float to uint16 is undefined in Go and differs on ARM), Pi `config.yaml` (by-id serial ports, push off, LabJacks off, port 502), systemd unit with `CAP_NET_BIND_SERVICE` and `Conflicts=kiln-gateway.service`, `build-pi.sh`.
- Found a real problem by running the unmodified binary on the Pi: east bus 0 of 31 meters read (Python: 14). A read-only raw probe (`pyserial` on the Pi, function 3 only) showed the cause: meters answer in 50 ms but the line then emits stray 0xFF bytes for up to 600 ms and once a corrupted byte count (`03 03 09 ...`); the goburrow RTU client never discards stale bytes. Fix: `gateway-go/rtu_transport.go`, a tolerant transport (drain, find the CRC-correct reply, reopen on I/O error, read functions only) with 14 tests built from the captured bytes. After it: east 14 meters plus 61, west 32, 39, 40 plus 31 (open), same as Python.
- Stopped and disabled `kiln-gateway` (Python) on the Pi, enabled `kiln-gateway-go` (port 502, runs as `admin`, not root). Python files stay in `~/kiln-gateway`.
- Go tests: 34 (config, store, TCP server, pusher, transport). Not done: push (no URL, no route), LabJacks (network), the RS-485 bias and termination (needs someone on site), a `-race` run (needs a C compiler on the laptop).

## 2026-12-19 — Owner context on the gateway readings
- Owner explained that only both ADAM converters are connected and the kiln is under work, so many meters are not on the bus and some have no sensor. Silent points and open readings (2214, 65535) are therefore expected; nothing in code or on the Pi was changed.
- Reworded `gateway-go/README.md` (new section on what the readings mean now; line noise marked low priority and tied to the full bus), `project/adam4561-pi-test-plan.md`, `.claude/CLAUDE.md` and `TODO.md` (the on-site RS-485 fix is now a later item, to recheck when the kiln is back and the bus is fully wired).
