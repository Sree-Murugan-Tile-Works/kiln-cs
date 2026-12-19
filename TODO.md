# TODO

## In Progress
- [ ] ADAM-4561 room temperatures on the Pi (`project/adam4561-pi-test-plan.md`): script, config, udev template and 23 tests written 2026-12-18 on the dev machine; next: owner plugs the converters into the Pi, we run `lsusb`/`dmesg`, fill the udev rule, run `scan_test.py --stage all` and record section 6; then decide the Go-to-Python port (owner to say which slave IDs are really connected)
- [ ] Nozzle CFD follow-ups (`project/nozzle-cfd-results.md` section 9): owner to measure the real P2 tap position (distance from the throat start and from the step back) and say whether the throat entrance is sharp or rounded, because C changes about 10 % for a 25 mm move of the tap; decide whether a tap in the flat part of the throat is wanted; check the validation reference values against a copy of ISO 5167-4; decide what to use the C = 0.72 result for
- [ ] PLC memory map and PID-on-Pi design (decided 2026-12-09, `project/plc-memory-map.md`): get the CX-Programmer project (`.cxp`, or a text/PDF export) to fix the real D addresses; owner to answer setpoint owner, warm vs cold PLC PID at takeover, safe RPM, heartbeat timeout, RPM unit (Hz vs RPM); check ST support for the CP2E in CX-Programmer 9.81
- [ ] Orifice-plate wording and model left in code: `fan-ctrl/config.py` descriptions of `c`, `a2`, `z`, the sim pages' labels, and `sim/` physics (`plate_beta`, `plate_cd`): decide whether to model the venturi-type nozzle (`project/hardware-overview.md` §2.1)
- [ ] Metal tunnel in Duct Studio: owner to look at it (Duct Studio, restart the server) and say how it really meets the brick tunnel's end (900 x 980 inside against 1060 outside; floor height), and confirm the access hole diameter (450, good to +-100) in `project/duct-studio-scan-model-plan.md`
- [ ] Metal tunnel in Duct Studio: face selection and dimension rows for imports (drawn only today)
- [ ] Flow simulation of the metal duct (Phase B in `project/duct-studio-fusion-plan.md`): owner's go-ahead, how the duct joins the brick tunnel (690 mm is the INSIDE throat diameter, owner 2026-12-12; `scan_studio/model/tunnel.yaml` still uses 690 as the outline, change it to 700 when the Duct Studio model and its tests are next touched)
- [ ] Scan Studio: look at `scan/07_12_2026_clean.glb` in the viewer (it has no texture); if it looks right run `python -m scan_studio.clean --use` to switch `scan.yaml` to it, then re-extract the model (`project/duct-studio-scan-plan.md`, "Cleaning the scan")
- [ ] Duct Studio scan: check the scan's scale against a known dimension, decide whether it shows the inside or outside of the duct, set `offset_mm` in `duct_studio/scan/scan.yaml` to line it up with the model, and export a raw point cloud (PLY or LAS) from the scan app (`project/duct-studio-scan-plan.md`)
- [ ] Fusion model: owner to check it against the real duct (built 2026-12-08, `duct_studio/README.md`)
- [ ] Reflash the CM5's built-in storage with Raspberry Pi OS 64-bit (desktop), hostname `KILNpi`, user `admin`: owner ran Imager 2026-12-02, flash **not yet verified**; next: confirm J2 is removed, connect Ethernet, SSH in and run the checks in `project/hardware-overview.md` §11.5.1 "Verifying the flash"

- [ ] Pi Wi-Fi (`LRL-Home`): static 192.168.1.230 on 2.4 GHz works but drops every few minutes (signal about -79 dBm); best-effort only, use Ethernet 192.168.100.20. Findings in `Claude_log.md` 2026-12-04. Optional: better signal (position, antenna, USB adapter) and a router-side reservation for .230
- [ ] Change the Pi's temporary password (`passwd`) and update `secrets.yaml` before any site network

## Done
- [x] CFD summary with figures and the formula comparison (2026-12-12): `project/nozzle-cfd-summary.md` (what was done, six figures in `project/cfd-figures/`, uncertainty table), `project/flow-formula-comparison.md` (legacy against geometry-based formula side by side, lookup tables, Q from both over the old logs, two plots); code `cfd/figures.py`, `cfd/fields.py`, `cfd.wsl.sample_case`, `tools/flow_compare.py`; 15 new tests
- [x] Nozzle CFD, stage 3 (`cfd/`, `project/nozzle-cfd-results.md`, 45 tests in `tests/cfd`): validation Venturi within 1.4 to 1.8 % of the published C, tunnel clean C = 0.722 (ring average 0.727), flat over throat Re 1.4e5 to 3.0e5; plates and grille -0.4 %; mesh and tap-position sensitivity; legacy `a2` is the throat area to 0.6 % and legacy `c` = 0.7 is close to the CFD C; the logged flow is 15.8 times the true m3/s (2026-12-12)
- [x] Nozzle flow from geometry: `tools/nozzle_analysis.py` (derives `Q = C * A2 * E * sqrt(...)`, areas at the taps for both throat values, lumped factor K against the 12 logged golden rows) with 21 tests in `tests/tools/test_nozzle_analysis.py`; K is 11.4 (690 inside) or 15.0 (scan 622.6), flat to 0.3 %, so the logs cannot give C (2026-12-12)
- [x] Sensor field wiring for the 80 ft armoured 4-pair cable, probe panel to control panel (`connection-diagram.md` §3.7, `sensor-wiring.svg`) (2026-12-12)
- [x] Connection diagram redrawn with the real terminal layouts of all four devices, editable source `project/connection-diagram.svg` (2026-12-12)
- [x] WSL Ubuntu 24.04 and OpenFOAM 12 (Foundation apt repo) installed and checked with the pitzDaily tutorial; steps in `project/nozzle-cfd.md` section 4 (2026-12-12)
- [x] `project/connection-diagram.md` 3.4: P1 and P2 current-loop wiring on the AD041 with terminal pins (2026-12-12); GEMS 2-wire assumption still to confirm against its datasheet
- [x] `project/connection-diagram.md` 3.5.1: thermocouple wiring through the TxRail-USB to the AD041 current input (2026-12-11); thermocouple type, range and whether it replaces the RTD still open
- [x] Copied the "Kiln PLC and HMI Prep" learning artifact to `learning/kiln-prep/` (local only, git-ignored: it holds manual and book page images and the repo is public); all PDFs were already tracked (2026-12-08)
- [x] Fusion 360 export of the metal duct, stages A1 to A5 (`project/duct-studio-fusion-plan.md`), commits f8f194f, 60befd5, 08f8edd, ee95cd0 and the docs commit; built in real Fusion through its MCP server, no unhealthy features (2026-12-08)
- [x] Service hatch closed but marked (green lid + label, `access.closed` in `tunnel.yaml`), P1 / P2 marked in Duct Studio, flue given the tunnel's arch profile; full suite 1339 passed (2026-12-08)
- [x] Rear corner plates (u 4240 and 5480), flow grille in the slot, brick flue (9100) and tapered brick chimney (1060 to 1000, 38.1 m assumed) added; 8 new tests, suite 1333 passed (2026-12-08). Owner to confirm: reference u 3850, inside vs outside sizes, chimney height, how the flue meets the chimney
- [x] Corner plates (410 wide x 190 long at 45 degrees), metal material for the imported tunnel, and the brick `airlock` lining between the track and the tunnel (chat #23 to #25); tests `test_airlock.py`, plate tests in `test_tunnel.py`
- [x] Metal tunnel attached in Duct Studio through `imports:` in `duct.yaml` (`duct_studio/imports.py`, `/shared/tunnel_model.js`); slot in the top wall only and a circular access hole from the scan; 34 new tests
- [x] Scan Studio clean tunnel model, stages S1 to S4: `model/tunnel.yaml`, `tunnel.py`, `analyse.py`, `static/js/tunnel_model.js`, panel and routes, 46 new tests; Scan Studio suite 166 passed (the Playwright errors seen after the IDE crash are gone)
- [x] Scan Studio: `scan_studio/clean.py` (merge and weld, remove debris, fill small holes, Taubin smoothing) with 12 tests; real scan goes from 437 pieces to 1, tap areas unchanged within 0.1 %
- [x] Duct Studio: fixed the arch cap tests and the closed-ends check for non-arch parts (plan 5, J4)
- [x] Duct Studio: Poly scan of the orifice-plate duct section (2026-12-07): GLB mesh and point cloud in the viewer, cut anywhere for the cross-section area, cloud download as LAS/PLY/PTS/XYZ; `duct_studio/scan.py`, `pointcloud.py`, `scan/scan.yaml`, 39 tests in `tests/duct_studio/test_scan.py`; decisions and findings in `project/duct-studio-scan-plan.md`. Not committed yet (shares files with the plan 3 work)
- [x] Duct Studio plan 3 stage E3 (selected edge length in mm, Note this length) and plan 5 (the brick track moved beside the tunnel's +x face, holes in the side of an arch_tube; commits fb75c63, 0022cfa, 330207d and the J3 commit) — 2026-12-08
- [x] Duct Studio plan 4 (fold/hide panels, dividers, label declutter, orbit, view cube) and the arch_tube tunnel with the owner's 12230 mm brick tunnel — 2026-12-08, commits b38f2a9 to fd8f151, bbad140, a0f790f; 384 tests
- [x] Duct Studio plan 2 (mm only, floor reference, openings with draft, Fusion cut) — 2026-12-07, stages A-E, commits b632cf9, b8a8467, 706e5f0, 3e5a755 and the stage E commit
- [x] Duct Studio 3D duct tool, stages 0-9 (viewer, top/side views, see-inside, selection, sketch, chat bridge, live reload and history, measure, Fusion export) — 2026-12-07, commits e137552 to this stage, 210 tests in `tests/duct_studio`
- [x] `calc_pv` changed to the legacy LabVIEW form (absolute pressure = gauge + 101325 Pa, T = °C + 273, `* 1000` outside the root) with golden tests from 12 real logged rows (`tests/fan_ctrl/golden_flow_points.csv`) in `tests/fan_ctrl/test_calculation.py`; `sim/instruments.py` now feeds °C; sim tests, `sim/report.py` prose, `simulation-report.md`, `pid-fan-report.md` (§3.5: the non-monotonic value and runaway were artefacts of the old code) and figures regenerated; full suite 744 passed (2026-12-06)
- [x] Old control-system data analysed (2026-12-06): `tools/kiln_logs.py` (loaders), `clean_logs.py` (abnormal-data flags), `legacy_flow.py` + `compare_legacy_flow.py` (legacy formula fitted: gauge pressure + 101325 Pa, `* 1000` outside the root, 0.18 % rms over 2021-07 to 2026-11), `weather_vs_kiln.py` (hourly join with `data/weather.db`, `project/weather-vs-kiln.png`), 51 tests in `tests/tools/`; full suite 712 passed; data format, units, stops (incl. the Nov 2026 kiln stop) and weather findings in `project/kiln-log-data.md`. Found that today's `calc_pv` is 2.2 times off the legacy formula when fed gauge pressures
- [x] Weather overview picture `tools/plot_weather.py` -> `project/weather-overview.png` (7 time-series panels incl. wind speed/gusts at 10 and 100 m, wind rose, wind by month and hour), 14 tests in `tests/tools/test_plot_weather.py`; data source and grid cells documented in `project/weather-data.md`; fixed the `fetch_weather.py` docstring about ERA5-Land; full suite 661 passed (2026-12-05)
- [x] Historical weather download `tools/fetch_weather.py` (Open-Meteo, ERA5 and ERA5-Land, hourly IST, 2020-01-01 to 2026-12-04, 60,581 rows per model into `data/weather.db`), 21 tests in `tests/tools/test_fetch_weather.py`; full suite 647 passed (2026-12-05)
- [x] Install CX-One Lite 4.61.1 (CX-Programmer 9.81, CX-Server 5.1.1.2) on the dev machine; checked drivers: FINS Ethernet and Omron USB drivers present, nothing more to install; USB not yet tested with a real PLC; details in `project/hardware-overview.md` §13.4 (2026-12-04)
- [x] Dev-machine SSH tool `tools/pi_ssh.py` (run / put / get, login from `secrets.yaml`, host key pinned, refuses PLC stop/program calls, refuses SSH-cutting commands without `--allow-network-change`), `tools/requirements-tools.txt`, 60 tests in `tests/tools/`; full suite 626 passed (2026-12-04)
- [x] Direct Ethernet link laptop to Pi working: Pi `eth0` profile `kiln-direct` 192.168.100.20/24, laptop `Ethernet` 192.168.100.50/24; the first cable was faulty (2026-12-04)
- [x] Install EasyBuilder Pro V6.10.02.497 on the dev machine (`C:\EBpro\`): zip tested, installer signature valid (Weintek Labs), installed 2026-12-03. Still to try: open `EasyBuilder Pro.exe`, create a cMT3072XH project and run `EasySimulator.exe`; check the PLC import tool (`PLC_import_tools\PLCImportControler.exe`) for loading CX-Programmer tags
- [x] Research PLC/HMI programming software (CX-One Lite for the CP2E, EasyBuilder Pro for the cMT3072XH, no open-source option) and record it in `project/hardware-overview.md` §13 (2026-12-03)
- [x] Temporary About / Approval page at `/about` (`sim/static/about.html`), linked from the side menu: try-it guide, architecture, who drives what, fail-safe table, decisions, execution plan, questions needing an answer; built from `project/` docs with decided/proposed/open badges, no addresses or logins. Needs refreshing whenever those docs change (2026-12-03)
- [x] Side menu on every simulation page (chimney page main, whole kiln one click away, open in new tab) — `sim/static/nav.js` (2026-12-03, 3f8e112)
- [x] Add Claude Code support files (`CLAUDE.md`, `CLAUDE-COMMON.md`, `PROJ_STARTER.md`, `.claude/skills/`) — bootstrapped from the `kl-mithunvel/claude` template repo
- [x] Document real field hardware (HMI/PLC/drive/sensors) and the orifice-plate formula mapping in `project/hardware-overview.md`; updated `CLAUDE.md` Platform Constraints/Deployment Notes accordingly

- [x] Extend `project/hardware-overview.md` with vendor-document data (new §11: TxRail-USB, CP1W analog units, ACS560/HMI facts, CM5 notes) and copy 8 reference files into `project/reference-docs/` (2026-11-14)
- [x] Read the owner's `docs/Kiln CS Fan PID.pdf` and the reachable vendor PDFs; add §12 (legacy wiring, network, PLC outputs, PIDAT) and corrections to §11 in `project/hardware-overview.md` (2026-11-14)
- [x] Agree the control architecture with the owner (PLC, HMI and ACS560 stay; Pi added as supervisor; lookup-table fallback; hardwired run/stop and E-stop) and rewrite `project/hardware-overview.md` §10, with matching updates to `.claude/CLAUDE.md`, `project/process-description.md` and `project/implementation-plan.md` (2026-11-14)
- [x] Process simulation physics core `sim/` (parameter registry with slider metadata, natural draft/chimney/orifice plate/fan model, instruments with PLC counts and faults, closed loop on the real `PIDController`/`FanDrive`/`Command`/`Scaler`) with 131 tests in `tests/sim/` (2026-11-14)
- [x] Process simulation GUI `sim/server.py` + `sim/static/` (Flask, vanilla JS): 45 sliders built from the parameter registry, PID/manual/off, sensor faults and drift, live schematic and four charts; run with `python -m sim.server` then open http://127.0.0.1:5002; 142 sim tests, full suite 266 passed (2026-11-14)
- [x] Simulation report `project/simulation-report.md` (+ figures in `project/simulation-report/`): causal chain, sensitivity ranking, interactions (fan vs draft, weather x kiln temperature, heat reuse before the plate, plate beta vs transmitter range, measurement errors), control-loop behaviour; generated by `python -m sim.report` from `sim/analysis.py` (2026-11-14)
- [x] Model corrected: heat reuse is inside the kiln tunnels before the plate (owner, 2026-11-14)
- [x] Publish a shareable approval page (who drives what, connections, fail-safe plan, execution plan) — https://claude.ai/artifact/QTxBwFJL4baTap6qoHf4Ba (2026-11-14)
- [x] Review all reference PDFs and project docs for pitfalls; download the missing CP2E (W613, W614), FINS (W342) and ACS560 firmware/hardware manuals into `project/reference-docs/`; write `project/connection-diagram.md` (block diagram, terminal tables, network plan, pitfalls, site checklist, draft memory map) (2026-11-16)
- [x] Apply the doc corrections from the 2026-11-16 review: `project/hardware-overview.md` (§6 body, §10.3, §10.5, §10.6 two 1-D tables, §10.10, §11.1-11.6, §12.2 no open-circuit detection on 0-10 V, §12.5), `.claude/CLAUDE.md` (run steps, target data flow, Known Technical Debt, requirements path, tests), `project/implementation-plan.md` (`fins` call shapes) (2026-11-16)

- [x] Browser-only build for GitHub Pages, built on branch `showcase` (2026-12-03): runner `tick`, shared `sim/web_api.py`, one front-end transport, bundled Pyodide, worker, `tools/build_pages.py`, workflow, `project/publishing.md`; 566 tests passed, verified in headless Chrome. Not live yet (see Not Started)
- [x] (Stages 1-5 done and committed 2026-12-03) Simple/advanced view for the duct simulation (`sim/static/gauges.js`, toggle in `index.html`/`app.js`): simple view has main settings (ambient, gas temperature, kiln pressure, Kp/Ki/Kd) plus six dials (fan rpm with commanded tick, flow with setpoint tick, PID output, P1, P2, gas temperature) beside the picture; advanced is the old page; 3 new tests in `tests/sim/test_simple_view.py`, sim suite 377 passed (2026-12-03).

## Not Started
- [ ] Analyse the firebox temperatures (ASCII logs, P01 to P60, 2020-10 to 2026-03) against the firing cycle and the flue flow: not started; needs the owner's confirmation of the units and the physical order of the points first (`project/kiln-log-data.md` section 2)
- [ ] Find the flow formula used before July 2021 (q was about 0.0413 of the legacy formula, 2.3 % scatter, another step about 2021-05-13); ask the owner what changed in the LabVIEW program (`project/kiln-log-data.md` section 1)
- [ ] Retake the simulation walkthrough screenshots (`project/simulation-walkthrough/`); they show the old legacy value of about 31, now about 40
- [ ] Guard `calc_pv` against impossible input (P2 above P1 still raises ValueError) in `plc.py: read_all` without changing the formula (existing debt item in `CLAUDE.md`)
- [ ] Retune the PID gains against the new `calc_pv` value (about 40 at the site point, was about 31; the report loop uses arbitrary gains), and decide the controlled variable (`project/pid-fan-report.md` §3.5: m³/s from ΔP or keep the legacy value, now characterised)
- [ ] Fallback lookup table: with absolute pressures `r` is about 0.9995, so the (`r`, `T`) grid must be very fine near 1 or the table should be over `P1 - P2` (`project/hardware-overview.md` §10.6)
- [ ] Program and test the fallback table in the PLC from the backup values in `project/hardware-overview.md` §10.6.1 (proposed, 2026-12-08): confirm the table form, transmitter ranges, `APR(069)` layout (W483), safe RPM and the behaviour above 260 °C
- [ ] Owner to confirm the inferred units (temp °C, p1/p2 Pa gauge, firebox points °C), the not-running periods in `project/kiln-log-data.md` section 3, and what changed in the flow formula before July 2021 (pre-2021-07 q is on another scale, unresolved)
- [ ] Ask the owner for DAQFactory data after 2026-03-25 (the supplied ASCII set ends there; LabVIEW logs run to 2026-11-27)
- [ ] Fan headroom: in 2026 the set point rose (q 49.3 in Oct 2026) and the fan sat at 400 to 446 of 450 rpm; check what the new PID will do at the limit (`project/kiln-log-data.md` section 3)
- [ ] Start logging site barometric pressure and wind on the Pi (hourly ERA5 is all there is to compare with today)
- [ ] Connect CX-Programmer to the CP2E (Ethernet first, USB as alternative), **upload** the program and I/O table and save the `.cxp` under a new name before any change; needs the PLC's IP address and, if the file is `.cxps`, its password (`project/hardware-overview.md` §13.4). Then check whether CX-Simulator supports the CP2E
- [ ] GitHub Pages: the site is live (last published 2026-12-03). Still to set (repository admin): a branch rule on `host` requiring a pull request and the "Publish simulation / build" check (`project/publishing.md`)
- [ ] After it is live: check the published site on the real host and in Firefox, Safari and a phone (so far only headless Chrome on the dev machine was used); refresh the About page whenever the design documents change
- [ ] Ask the Omron distributor: CX-One Lite Ver.4 price and licence, trial availability, minimum CX-Programmer version for CP2E-N (answered: 9.72, we have 9.81), and whether Lite includes an offline PLC simulator for the CP2E (`project/hardware-overview.md` §13.1)
- [ ] Simulation hosting for other viewers (undecided by the owner 2026-12-03): the server keeps one shared simulation, so it would need one simulation per visitor; GitHub Pages cannot run Python (options: free Python host, or an in-browser Pyodide port); keep site documents out of any public repo
- [ ] Plan `project/data-and-comms-test-plan.md` (written 2026-12-03), four pieces of work:
  - [ ] (1) Duct/tunnel/chimney survey: owner measures (from 2026-12-04) and hands over; then write `project/site-survey.md`, update `sim/` parameters and re-run `python -m sim.report`
  - [ ] (2) Legacy LabVIEW data: **logs loaded, cleaned and the legacy formula reproduced 2026-12-06** (`project/kiln-log-data.md`); golden points saved (done 2026-12-06), test 2-D vs two 1-D tables against an agreed error limit, write `project/lookup-table-feasibility.md`
  - [ ] (3) Network and comms test on real hardware: first the simulated PLC link, YAML config and `tools/comms_check.py --sim` with tests, then steps H0-H9 read-only first (never FINS stop/program-write), results in `project/network-test-results.md`
  - [ ] (4) TxRail-USB output 0-10 V to 4-20 mA: install SigNow (download button needs a browser: https://www.novusautomation.com/en/product/configurators/signow/downloads), verify its signature, add the Desktop shortcut, then bench procedure, rewire, AD041 code `01` to `10`, fault bands; do the scaling and fault-band tests on the dev machine first. The `txrail-usb.criptografado_v200.zip` in `reference-docs/` is firmware only, not the software
- [ ] Pi robustness (`project/pi-robustness-plan.md`, proposed 2026-12-03): industrial eMMC/NVMe, hold-up power supply, hardware watchdog, read-only root with overlay, systemd services with `Restart=always` and watchdog fed after a full PID pass, PLC-side RPM clamp and rate limit, two-way heartbeat, pinned libraries (`uv` lock), automatic OS security patches only, scheduled maintenance-window reboot with a "maintenance" flag, A/B update with rollback, monitoring to HMI alarm bits, cold-spare Pi, failure drills; answer questions R1-R4
- [ ] Use the `sim/` simulation to measure how far flow drifts during a 2-minute and 10-minute hold-last-RPM, to set the heartbeat timeout and safe-RPM delay (awaiting owner OK, question R4)
- [ ] Network separation (decided 2026-12-03, `project/network-and-control-decisions.md` D1): get a second Ethernet port on the Pi (carrier board or USB adapter), agree the company-side address with IT, write the Pi firewall (forwarding off, control side only to PLC port 9600, company side SSH and dashboard only), key-only SSH, login on every dashboard page and HTTPS, never call the FINS stop/program-write calls; add a second Ethernet port to the carrier-board requirements in `hardware-overview.md` §11.5
- [ ] Answer the open questions in `project/network-and-control-decisions.md`: Q3 (HMI LAN1 stays on the company LAN?), Q5 (PLC maintenance route), Q6 (company IT rules), Q-N1 to Q-N6 (second port, remote write policy, HTTPS, address, PLC password and RUN mode, cable length), Q-P0 to Q-P5 (is PID on the Pi decided, attended kiln, hold-last vs safe RPM, RPM path, fate of the PLC PID)
- [ ] If PID on the Pi is confirmed (decision 15): update `hardware-overview.md` §10.2/10.4/10.5/10.6/10.9, the memory map in `connection-diagram.md` §10 and the `.claude/CLAUDE.md` data flow; build manual-RPM-on-HMI fallback with bumpless handover first, open-loop RPM table later if the kiln can be unattended
- [ ] Sensor relocation to the process (owner, 2026-12-02), documented in `project/connection-diagram.md` §3.4-§3.6: (a) switch the TxRail-USB output from 0-10 V to 4-20 mA (USB software, rewire to the 2-wire loop, AD041 input 3 range code `01` to `10`, recheck `eng_min/max`); (b) read the GEMS 5266250LBHT1C datasheet (2-wire?, minimum supply, 12 mA = 0 Pa?, fault current) and add it to `project/reference-docs/`; (c) measure run lengths and choose the cable (shielded twisted pair, 1.0 mm², high-temperature jacket near the duct) and the TxRail field enclosure or head-mount; (d) identify the ambient temperature sensor and confirm it is 4-20 mA [dropped 2026-12-12: no ambient sensor input]; (e) update the `fan-ctrl` fault bands for 4-20 mA on all channels
- [ ] After the reflash, check SSH access to the CM5 (`ssh admin@KILNpi.local`), change the temporary password to a strong one, and set up the `kiln-cs` virtualenv on it
- [ ] **Get team review** of `project/whole-kiln-simulation-plan.md` (stage 2: ring of 60 fireboxes, moving fire, dampers, fuel feeding by firing plan, tile and brick heating, built on stage 1) and answer its §7 questions (ACS 550 vs ACS560, LabVIEW vs PLC on site, chimney 120 vs 125 ft, legacy formula scaling, reuse of the VelKilnMaster cold-start model)
- [ ] Collect calibration data for the simulation and for `calc_pv` golden tests: LabVIEW minute logs (`C:\Labview-Logs\` on the SCADA PC: P1, P2, exhaust temperature, flow, rpm), firebox temperature and event exports from the VelKilnMaster database, the ID fan curve or nameplate, main flue and damper flue cross-sections
- [ ] Resolve why the legacy flow formula with the VelKilnMaster constants (C 0.7, A2 0.6096, M 89) does not reproduce the screenshot value 40.33 at P1 119.2 Pa, P2 87 Pa, 130.4 degC (gives about 1608 with the gauge ratio, about 65 with absolute pressures)
- [ ] **Get team review** of `project/simulation-upgrade-plan.md` (plate moved to between fan and chimney, heat reuse removed, tapered square chimney 125 ft / 5 ft base / 3 ft top, atmosphere with height, temperature-coloured tube with density particles, more calculations) and answer its §8 open questions; then implement in one pass
- [x] Correct `project/process-description.md` §2: the orifice plate is between the fan and the chimney, not upstream of the fan (owner, 2026-11-16); done as part of the simulation upgrade — done 2026-11-17 in build stage E
- [ ] Close the site verification checklist in `project/connection-diagram.md` §9 (channel order, signal types, pressure sign, PLC Setup, drive parameter backup, STO jumpers, HMI model)
- [ ] Sensor fault detection by count bands as well as the 8000 code (TxRail failure gives about 6190 or -75 counts, not 8000); consider moving T from 0-10 V to 4-20 mA for wire-break detection (`project/connection-diagram.md` §8 items 1-2)
- [ ] Guard `calc_pv` inputs in `fan-ctrl/plc.py: read_all` (P1 = 0, ratio above 1 or negative, AD041 zero counts at power-up) without changing the formula
- [ ] Resolve the mismatch between `calculation.py` `__main__` constants and `config.py` defaults (`a2`, `z`, `r`, T units) before writing golden tests
- [ ] Decide the fallback table form: two 1-D `APR(069)` tables, g(T) and h(P2/P1), instead of a 2-D table
- [ ] Decide whether the speed reference really moves to the HMI or stays on the existing PLC-to-drive signal / a PLC serial option board (`project/connection-diagram.md` §8 item 17)
- [ ] Set ACS560 58.14 (default Fault trips the drive), 58.15, 58.16 and 28.41 before the HMI carries the reference; write down the RPM-to-Hz conversion
- [ ] `fan-ctrl/plc.py`: socket timeout on the FINS connection, use only memory read/write calls, heartbeat incremented only after a successful pass; drop or repurpose the unused `dest_node_address` / `src_node_address` defaults
- [ ] `project/reference-docs/` is now about 147 MB (one file is 83 MB): decide git-ignore vs Git LFS before committing
- [ ] Get the CX-Programmer project (`.cxp`) and Weintek project (`.cmtp`) from the site: DM map, PIDAT constants (P band, Ti, Td, sampling period, forward/reverse, limits), scaling, how `min_RPM` is chosen, how the speed reference leaves the PLC
- [ ] Get a parameter backup from the installed ACS560 (macro, comms-loss action, reference source) and confirm whether the HMI writes drive control words over RS-485
- [ ] After the simulation, decide whether the Python PID (simulation only) must match the PLC's PIDAT behaviour (2-DOF PID with proportional band); note differences in `project/hardware-overview.md` §12.7
- [ ] Download the 6 reference files over 10 MB manually from the Drive folder (ACS560 firmware/HW/QISG, CP2E HW/SW manuals, SigNow installer) into `project/reference-docs/`, then read the ACS560 Modbus register map and comms-loss parameters
- [ ] Decide whether `project/reference-docs/` is committed, git-ignored, or moved to Git LFS (about 9 MB of PDFs now)
- [ ] Resolve the open questions in `project/hardware-overview.md` §10.10 and §11.7 (safe RPM and timeouts, PLC-failure behaviour, TxRail probe/range, CM5 carrier board)
- [ ] **Get team approval** of the architecture in `project/hardware-overview.md` §10 (approval page: https://claude.ai/artifact/QTxBwFJL4baTap6qoHf4Ba, private until shared); then regenerate `project/implementation-plan.md` phases from §10.8–§10.9
- [ ] **Pi supervisor architecture (2026-11-14):** Pi reads PLC counts over FINS, runs `calc_pv`, writes flow plus a heartbeat to the PLC; PLC runs the PID; HMI bridges the demanded RPM to the ACS560 over Modbus (see `project/hardware-overview.md` §10)
- [ ] Build a simulated PLC link and a simulated drive with the same interface/data shape as the real ones, so the loop and the failure drills run on the dev machine
- [ ] Write the fallback table generator: 2-D flow table over (P2/P1, T) from the unchanged `calc_pv`, with the PLC-side integer scaling, grid and edge behaviour, plus interpolation tests
- [ ] Define the Pi-to-PLC memory map (counts, flow, heartbeat, setpoint, demanded RPM, status) and the heartbeat timeout/return rule; confirm FINS/TCP on the CP2E Ethernet port
- [ ] PLC program changes (flow source selector, heartbeat watch, table lookup, safe-RPM handling): specify them for the PLC programmer; they are not Python work
- [ ] Decide what the fan does if the PLC itself fails (e.g. HMI writes the safe speed when the demanded RPM goes stale)
- [ ] Set the ACS560 comms-loss action and the safe RPM; read the firmware manual's embedded-fieldbus chapter first
- [ ] Define the numeric safe RPM, the heartbeat timeout and the comms-loss timeout with the process owner
- [ ] Write failure-drill procedures for each row of `project/hardware-overview.md` §10.5 (unplug the Pi, disconnect RS-485, sensor fault, table out of range)
- [ ] Choose the CM5 carrier board against the requirements in `project/hardware-overview.md` §11.5 (Ethernet, 24 V, RTC, watchdog, DIN rail, eMMC/NVMe, display)
- [ ] Log first: Pi reads and logs flow in parallel while the PLC controls, to compare and to capture golden-test data for `calc_pv`
- [ ] Move hardware addresses/ports/serial settings into YAML config (not driver code)
- [ ] Gather any old-system records (original equation/constants, logged P1/P2/T/Q data) and confirm whether the `calculation.py` `__main__` example is a real operating point
- [ ] Add golden/characterisation tests for `calc_pv` pinning current behaviour before any change (see `project/process-description.md` §3)
- [ ] Answer the open process questions in `project/process-description.md` §8 (plate/fan position, ranges, what the "control system change" covers, ambient T usage)
- [x] ~~Write a plan in `project/` for the simulation~~ — owner gave direction in chat and asked for implementation directly (physics core first, then GUI); design notes are in the `sim/plant.py` docstring
- [ ] Decide how the ambient temperature sensor is used (logging, compensation, feed-forward) and add an `ambient_t` input if needed (dropped 2026-12-12: no ambient sensor input)
- [ ] Flag stuck/implausible pressure readings (tar/condensate fouling of impulse lines) in `plc.py`/`main.py`
- [ ] Wire up real `fins.tcp` reads/writes in `fan-ctrl/plc.py` — REINSTATED 2026-11-14: the PLC stays, so this is the Pi-to-PLC link. The 2026-11-13 "superseded" note is withdrawn. The write path now carries flow plus heartbeat instead of a commanded RPM (see `project/hardware-overview.md` §10.9)
- [x] Fix `fan-ctrl/pid.py: PIDController.set_cfg` — `ki`/`kd` are never read from config (only `kp` is set, three times) — fixed, added `__main__` test block
- [ ] Handle negative analog-input values in `fan-ctrl/plc.py: read_all` (existing `# todo` in source) — counts are two's complement (−300…6300) and 8000 is the open-circuit code (`project/hardware-overview.md` §11.3); handle both in the Pi-side PLC reader; suction gives negative gauge readings
- [x] Remove leftover debug `print()` calls in `dashboard/web.py` — removed in dashboard rewrite
- [x] Add a `pytest` test suite for `fan-ctrl` and `dashboard` — 60 tests across fan_ctrl (utils, calculation, pid, command, fan_drive, config, dbwriter) and dashboard (all API routes + coerce_for_type)
- [x] Create shared `requirements.txt` (project root, UTF-8) covering both fan-ctrl and dashboard packages; add `setup.bash` for one-command Pi bootstrap
- [ ] Wire `fan-ctrl/main.py` to call `dbwriter.log_error()` on PLC comm failures and other runtime errors
- [ ] Document a deployment target and fill in `CLAUDE.md`'s Deployment Notes section
- [ ] Decide and implement the PLC↔ACS560 drive command path (analog setpoint vs. Modbus) for `plc.py`/`fan_drive.py` (see `project/hardware-overview.md` §6)
- [ ] Confirm the CP2E-N30DT1-D has (or will get) the analog I/O module(s) needed for the 2 pressure transmitters + temperature sensor (see `project/hardware-overview.md` §4)
- [ ] Verify whether `calc_pv` should use absolute or gauge P1/P2 (sensors are gauge, vented to atmosphere) and whether `T` should be Celsius or Kelvin (see `project/hardware-overview.md` §7)
- [ ] Simulation follow-ups: run the legacy `calc_pv` in the sim loop once its input units are known (currently a clean orifice-equation estimate is used), simulated PLC/drive twins with the Pi-to-PLC memory map, heartbeat/lookup-table failure drills, feed-forward on ambient temperature, replace placeholder parameters with site values
- [ ] Review `project/simulation-report.md` with the owner/team; replace placeholder parameters with site values in the order the report ranks them (duct diameter, plate bore, gas molar mass, plate Cd, chimney height, gas temperature at the plate)
- [ ] Check the transmitter range against the fan's top speed (placeholder P2 reaches 108 % of range at maximum rpm) and decide the minimum fan speed deliberately (sets the lowest holdable flow)
- [ ] Confirm the PLC's PID (PIDAT) has anti-windup and bumpless start; the simulation shows ~19 minutes recovery without anti-windup after 10 minutes of saturation
- [ ] Build the simulation in stages A-J per `project/simulation-build-plan.md` (one commit per stage). Stage 1 (A-E) done 2026-11-17: commits d1e166a, 6647663, 399bea4, 774740a and the stage E commit. Stages F, G done; H done 2026-11-17 (fuel, combustion, gas, tile and brick heat, drying, commit 07ab14e); I done 2026-11-17 (kiln page at /kiln); J not started (needs site data)
- [x] Correct the legacy formula figures in `project/whole-kiln-simulation-plan.md` §7 item 4 (see build plan §5) — done 2026-11-17
- [ ] Site check: speed step test (rpm against P1, P2) to explain the 200 Pa after the plate and the legacy value behaviour
- [ ] Decide the minimum fan speed: model says P2 is unreadable below about 245 rpm with 0-250 Pa transmitters
- [ ] Whole-kiln model calibration (stage J): replace the tuned placeholders in `sim/kiln/params.py` (brick mass 25 t, gas-to-tile and gas-to-brick h*A 1500 W/K, wall loss 22 W/K per unit, porthole area and open time, burn time constant, recipe shape) using the 60 firebox temperature logs and the LabVIEW exhaust logs
- [ ] Read the firing plan workbook (`Kiln Firing Schedule.xlsx`) for the real charge weights per box, the coal stages and which boxes carry conditions; the model uses a ramp-hold-taper shape scaled to 724 kg
- [ ] Check the kiln page (`/kiln`) and the exhaust page at phone width in a real browser; headless screenshots at 420 px looked clipped and could not be trusted
- [ ] Kiln page: offer a flow setpoint (fan speed solved to hold it) as well as a fixed fan speed; join the kiln model to the stage 1 PID loop for control studies
- [ ] Kiln model: decide whether tiles should also dry below 100 degC (pre-drying "sweating") and whether the handling zone needs its own cooling model (brick there now loses heat only through the wall)
- [ ] Kiln model: make handling-zone rooms cool realistically (air through open doors, unloading time) before tiles are reloaded; the model leaves them at 75-150 degC
- [ ] Kiln model: replace the tuned wall loss (45 % of fuel heat) with a value from the insulation data or site measurements
- [ ] Review `project/simulation-walkthrough.md` with the team and carry out the site actions in its section 6 (speed step test first)
- [x] PID and fan edge-case report — `project/pid-fan-report.md`, `sim/pid_edge_cases.py`, `tests/sim/test_pid_edge_cases.py` (done 2026-11-17, not yet committed)
- [ ] P0 bug: `fan-ctrl/main.py:85` reads `plc.FlowData.q_avg` (class attribute, raises AttributeError); should be `kiln_plc.data.q_avg`
- [ ] P0 bug: the PID setpoint never comes from `PID <sv>` (`cmd.value` is used only for MAN); decide how `config.set_point` and the command relate
- [ ] P0: `main.parse_cmd` only catches `ValueError`; `Command("")`/`Command(None)` raise `IndexError`/`AttributeError` and kill the DAQ thread; `Command` accepts `PID nan`, `PID inf`, `PID -5`, trailing junk
- [ ] P0: `FanDrive`/`PIDController` turn NaN into maximum speed (450 rpm) / permanent NaN; add input guards that fall back to the safe speed
- [ ] P0: OFF commands 0 rpm in `main.py`; the architecture says the Pi never stops the fan
- [ ] Decide the controlled variable: the legacy `calc_pv` value is not monotonic in fan speed (peaks near 290 rpm), so a PID on it has the wrong sign above that; options are m3/s from plate ΔP, ΔP itself, or the legacy value (see `project/pid-fan-report.md` §3.5)
- [ ] PID robustness: output limits, back-calculation anti-windup (1740 s recovery today in the PID-fan campaign), integral stored in rpm (gain edits jump the fan 78 rpm), bumpless transfer, `dt` guard, derivative on filtered measurement; apply to the Pi-side PID or use as the checklist for the PLC PIDAT block
- [ ] Resynchronise `main.daq_pid` `next_time` after a stall (back-to-back scans give a tiny dt and a derivative spike)
- [ ] Config defaults: `pid_min_rpm`/`motor_min_rpm` default to 0 (resonance band reachable), `kp = ki = kd = 0`, `set_point` in legacy units; make the defaults safe
- [ ] Re-check hunting below 2.7 m3/s with sensor noise on (not covered in the PID-fan campaign)

- [ ] Check the 07_12_2026 scan scale and inside/outside against a known dimension, then set `offset_mm` in `duct_studio/scan/scan.yaml`

- [x] Scan Studio (2026-12-08): placement, P1/P2 markers, tap areas and extracted model, built as its own tool `scan_studio/`; the scan was removed from Duct Studio

- [ ] Scan Studio: owner to mark the real P1 and P2 on the scan, measure the wall thickness (5 mm is a placeholder), and check the scan's scale against a known dimension
- [ ] Scan Studio: add the extracted duct model (`scan_model.json` + `scan_model.js`) to Duct Studio (the owner said later)
- [ ] Duct Studio: owner to confirm the plan 5 assumptions (hole 830 or 840 wide, the track's extent along the tunnel, wall thicknesses 150, floor slab) in `project/duct-studio-plan-5-side-junction.md`

## Not Started (added 2026-12-09)
- [ ] Cover part 2: confirm what the part is with the owner, then build a clean model (plates, ribs, round opening) and attach to part 1 (dimensions given by owner)
- [ ] scan_studio.clean: make it work on 1M+ triangle scans with embedded textures (memory)

## Not Started (added 2026-12-12)
- [ ] PLC to drive wiring (`project/connection-diagram.md` 6.4): (DI1 settled 2026-12-12: PLC output only, no start/stop switch; the HMI needs a stop button) decide which speed source wins (DI5 pulse or Modbus), and the RPM to pulse-frequency table; confirm CIO 100.02 (output terminal `02`) and CIO 0.10 (input terminal `10`), chosen 2026-12-12, are unused in the PLC program, check which `COM(+)` serves them on the real unit and feed +24 V into those `COM`s (`connection-diagram.md` 6.5); confirm group 11 parameters and RO3 terminal order on the drive

## Not Started (added 2026-12-12, PLC exploration)
- [ ] Confirm the real CP2E-N30 DM range (CX-Programmer 9.81 offers only CPU types E and S; E stops at D1499) before fixing the memory map addresses
- [ ] Offline exploration still to do: exports (.cxt, symbols, PDF), CX-Programmer simulator, EasySimulator, ABB Modbus RTU entry and COM2 settings in EasyBuilder, tag import (a file dialog was refused, so save one throwaway project in `learning/plc-explore/` first)
- [ ] Test calling PIDAT, APR, SCL and FLT from an ST function block
- [ ] Add the drive and motor setup chat and the learn-PLC chat to the repo (not pasted yet)

## Done (2026-12-12, connection diagram cleanup)
- [x] Removed the ambient temperature sensor and the kiosk monitor from `project/connection-diagram.md`; chose CIO 0.10 (fault input) and CIO 100.02 (start/stop output)
- [x] Removed the ambient sensor and kiosk monitor mentions from the other docs (`CLAUDE.md`, `hardware-overview.md`, `implementation-plan.md`, `network-and-control-decisions.md`, `plc-memory-map.md`, `process-description.md`, `sim/static/about.html`); weather in the simulation and `tools/weather_vs_kiln.py` is physical ambient temperature, not a sensor, and stays

## Not Started (added 2026-12-12, TxRail-USB link)
- [ ] TxRail-USB is not detected over USB (`project/txrail-usb-troubleshooting.md`): test the cable on another device, then the unit on a second PC with SigNow; if still unseen, ask the supplier or Novus for a replacement
- [ ] Bench loop-current check of the TxRail without USB (section 3 of the same file): record the real output type (0-10 V or 4-20 mA), programmed span and fail direction, then update `connection-diagram.md` 3.5

## Done (2026-12-14, PWM port check)
- [x] Checked the CP2E manuals (W614 §13-1-1, W483 p. 2-358): `PWM(891)` exists only on CIO 100.01 (port `#1000`), not on CIO 100.00; the speed signal on 100.00 stays a pulse train (`SPED`/`ACC`) into DI5. Corrected `project/connection-diagram.md` (§6.3, drawings, PLC program checklist), `project/connection-diagram.svg` (DI5 label) and `project/hardware-overview.md` (§12.3, §12.9); re-rendered `~/Desktop/kiln-connection-diagram.png`
- [ ] Confirm on the real unit that CIO 100.00 and CIO 100.01 are unused in the PLC program and which `COM` serves them (open item in `connection-diagram.md` §8)

## Done (2026-12-19, TxRail replaced by Selec PID500-U-C-1)
- [x] Document the Selec PID500-U-C-1 (3-wire Pt100 in, active 4-20 mA retransmission out, converter only) in `project/connection-diagram.md` §3.5, §3.6, §3.7, §7, §8 and the checklist, from `docs/PID500-U_Operating_Manual.pdf`; `connection-diagram.svg` and `sensor-wiring.svg` redrawn (pair 3 now carries no +24 V; mains feed in the probe panel); `hardware-overview.md` §11.1, test plan §4 and the other mentions updated
- [x] PID500 manuals committed to `docs/` (`1d4de70`, `4d23f1b`)
- Superseded by this change (kept for the audit trail, no longer to do): the TxRail 0-10 V to 4-20 mA change, the TxRail USB link items of 2026-12-12 and the thermocouple-on-TxRail item (old §3.5.1)

## Not Started (added 2026-12-19, PID500)
- [ ] On the unit: confirm AO terminals 8/9 (the manual text says "4 and 5"), set input PT100 + DIP switch, main output Relay 2 + `4-20`, `A-LO`/`A-HI`, `S.ERR`; bench check per `project/data-and-comms-test-plan.md` §4
- [ ] Decide the PID500 location (probe panel assumed, needs a fused mains feed) and the Pt100 type (Pt100 vs Pt1000)
- [ ] Fault handling for T: count-band check for a failed Pt100 (`S.ERR` level reads as a normal value) and optional sensor-break relay to a spare PLC input
- [ ] Ask Selec or test whether the analog output is isolated from the RTD input (not stated in the manual)
