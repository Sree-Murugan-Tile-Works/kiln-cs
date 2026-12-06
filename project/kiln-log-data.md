# Old control system logs: format, quality and findings

The kiln's old SCADA PC (DAQFactory + LabVIEW, see the VelKilnMaster repo, `docs/Kiln-Domain.md`)
kept two sets of logs. The owner supplied them on 2026-12-06 as `data/kiln_fan_cs.zip`
(zip inside zip). Both are unzipped to `data/kiln_fan_cs/` (git-ignored, about 190 MB).
Analysis tools are in `tools/`; every number below can be regenerated with them.

| Tool | What it does |
|------|--------------|
| `tools/kiln_logs.py` | Loads both log sets into numpy arrays (cached as `.npz` in `data/kiln_fan_cs/cache/`; first load takes about 1.5 min) |
| `tools/clean_logs.py` | Flags abnormal rows (garbage values, stuck sensors, fan off, cold) and lists the stop periods. Deletes nothing |
| `tools/legacy_flow.py` | The legacy LabVIEW flow formula as reconstructed here |
| `tools/compare_legacy_flow.py` | Scores candidate formulas against the logged flow |
| `tools/weather_vs_kiln.py` | Joins the hourly logs to `data/weather.db`, reports correlations and a fan-speed fit, writes `project/weather-vs-kiln.png` |

Run each as `python -m tools.<name>` from the project root with the virtualenv active.

## 1. LabVIEW flow logs

`data/kiln_fan_cs/Labview-Logs/Labview-Logs/DD-MM-YYYY.txt`, 2,320 files, one per day.

- Tab separated, no header, one row per minute (1,440 a day), plant local time (IST).
- Columns: `HH:MM`, **temp**, **q** (flow), **rpm**, **p1**, **p2**. The order was given by the owner and
  matches the VelKilnMaster doc ("Exhaust air Temp, Flow, RPM_Rnd, P2, P1").
- 3,337,083 rows from 2020-07-22 15:25 to 2026-11-27 09:58. Every line parsed; none malformed.
- Missing time: nine gaps of an hour or more (longest 8 h on 2025-10-02) and many 2-minute holes.

### Units (inferred, please confirm)

| Column | Unit | Evidence |
|--------|------|----------|
| temp | °C | Typical 120 to 150. The LabVIEW formula adds 273, and the fit below needs that. The VelKilnMaster doc says RTD in °C |
| p1, p2 | Pa, **gauge** | Typical 100 to 190 Pa. The transmitters are 0 to 250 Pa (doc). The formula only fits if 101325 Pa is added to each |
| q | unit not known | Computed by the formula below, not independently measured. The VelKilnMaster doc calls it mass flow rate; the owner should say the unit |
| rpm | fan rpm, rounded (`RPM_Rnd`) | Drive limit is 450; typical 300 to 430 |

### Formula (legacy, reconstructed)

From **2021-07-01 to 2026-11** the logged q equals

    q = 0.7 * 0.6096^2 * 1000 * sqrt( 2*Z*R*(T+273)/M * k/(k-1) * ( r^(2/k) - r^((k+1)/k) ) )
    r = (p2 + 101325) / (p1 + 101325),  Z = 0.98128836, R = 8.3145, M = 89, k = 1.4

to a median ratio of 1.0012 and 0.18 % rms scatter over 2.7 million rows (`tools/legacy_flow.py`).
The LabVIEW front panel example (T 130.383, p1 119.2, p2 87, Q 40.3317) gives 39.85 (1.2 % off;
the panel shows a filtered Q with instantaneous pressures).

How it was pinned down (all on the 2021-07 to 2025 rows):

- Pressures as **absolute** (gauge + atmosphere): scatter 0.20 %. As gauge ratio: 6.1 % and the scale
  is off by 25 times.
- Atmosphere term: a constant 101325 Pa fits slightly **better** (0.20 %) than the real hourly
  barometric pressure from ERA5 (0.23 %), so the old VI used a constant.
- The `* 1000` is outside the square root and `A2` is 0.6096² (the config default).
- `Z` differs in the fifth digit between the LabVIEW notes (0.98128836) and `config.py`
  (0.981213836). The logs cannot tell them apart (0.008 %).

### `fan-ctrl/calculation.py: calc_pv` (changed 2026-12-06)

Until 2026-12-06 `calc_pv` did **not** reproduce the old system. Fed the PLC's gauge pressures it was 2.2 times off (°C in)
or 1.29 times off (kelvin in, as the simulation fed it), with 6 % scatter either way, because (1) it took the ratio of
gauge pressures and (2) it had the `* 1000` inside the root. It was changed to the legacy form on that date, with the owner's
approval:

| | median q_logged / q_formula | scatter |
|---|---|---|
| reconstructed legacy formula (`tools/legacy_flow.py`) | 1.0012 | 0.18 % |
| `calc_pv` before the change (config defaults, gauge Pa, °C) | 2.22 | 6.0 % |
| `calc_pv` after the change (same inputs) | 1.0012 | 0.17 % |

Inputs are now gauge Pa and °C; the function adds 101325 Pa and 273 itself. Golden tests: 12 real logged minutes
(`tests/fan_ctrl/golden_flow_points.csv`, 2021-08 to 2026-08, each within 1 % of the logged q and pinned to 1e-9), the LabVIEW
front panel example, and agreement with `tools/legacy_flow.py`. Effects: the value at the site point is about 40 (it was 31), so the
PID gains must be retuned against it; the simulation's legacy value is now monotonic in fan speed and independent of back-pressure
(`pid-fan-report.md` §3.5, `simulation-report.md` §5); the PLC fallback table now works on `r` near 0.9995
(`hardware-overview.md` §10.6). The `__main__` example had R = 8.3245 (typo for 8.3145) and is fixed.

### Unresolved: July 2020 to June 2021

Before 2021-07-01 the logged q is a different scale: about 0.0413 of the formula above, with 2.3 % scatter
(worse than later), and there is a further step on about 2021-05-13 (q 1.8 to 1.4). A new formula version, area or unit was in use.
Not solved. Do not mix this period with later q. The owner may remember when the VI was changed (q jumps between 2021-06-26 and 2021-06-30; the tool reports 2021-07-01 because the kiln was stopped until then).
The step day was found automatically (`find_scale_changes`): the daily median q jumps 25 times.

## 2. DAQFactory ASCII logs

`data/kiln_fan_cs/ASCII/ASCII/KilnDA_YYMMDD_HHMMSS.csv`, 10,117 files (each has a `.csv.head` sidecar
that repeats the column names and says `Interval: 60`).

- Comma separated, header `TheTime,P01,...,P60,ExhaustTemp_Fan`, one row per 60 s: 2,876,151 rows,
  2020-10-03 to **2026-03-25** (nothing after that in the zip).
- `TheTime` is a Unix-style number, but it is the **plant local clock stored as if it were UTC**: outages in
  this set line up to the minute with outages in the LabVIEW set only when no timezone is applied
  (2021-06-22 10:46:38 to 13:23:35 here against 10:46 to 13:25 there; three more outages agree).
  File names use the same clock.
- **P01 to P60 are the 60 firebox temperature points** (answer found in the VelKilnMaster
  `DAQFactory Channel Table.csv`: Modbus RTU over two RS485 buses, P01 to P30 plus point 61 on the east
  bus `Kiln_East_Temp`, P31 to P60 on the west bus `Modbus_West`). Typical 300 to 400 °C
  (design hot-face temperature is 900 °C). The hottest point is typically P33. Units are presumably °C; unconfirmed.
- `ExhaustTemp_Fan` is point 61, the exhaust temperature at the fan. It averages about 4.7 °C above the LabVIEW
  temp (different sensor, same duct); hourly correlation 0.74.
- Error values: 1.1 % of fields empty (offline; loaded as NaN), 0.44 % exactly 0, 0.35 % above 1300
  (including 2,278 values of 65535, the U16 error code). P25 is valid only 62 % of the time (faulty probe).
  The loader keeps these as they are; filter on 30 to 1300.

## 3. Abnormal data and the November 2026 stop (`tools/clean_logs.py`)

Faults found in the LabVIEW logs (a value that is not a real reading):

- `temp` garbage such as -2.4e13 (1,451 rows); `p1`/`p2` such as 230,882 or -375;
  `rpm` of -385 to -374 as an off/no-signal value (131,685 rows) and spikes up to 12 million.
- A flat-lined temperature, p1 or p2 for two hours or more (about 0.1 % of rows). **Not** a fault: rpm and q
  holding one value for hours. The PID does that (q 49.3 for days in Oct 2026).

**November 2026, the data that did not make sense:** the fan ran at 400 to 436 rpm until 1 Nov, fell to 353 on 2 Nov, to about
80 to 90 on 3 to 4 Nov, to 43 on 5 to 7 Nov and read -385 from 8 Nov. From 4 Nov 00:53 to the end of the logs (27 Nov) the
kiln was not running: the temperature fell from 333 to 26 °C, p1 from 195 to 5 Pa, p2 reached its floor of -2,
and q (still computed from those pressures) fell from 87 to 16. This is the flue and kiln cooling, not
control data. Excluded by the `running` flag.

Not-running periods of a day or more (fan off, flue cold or sensor fault; **please check these against what you remember**):

| From | To | Hours |
|------|----|-------|
| 2021-05-15 | 2021-06-22 | 916 |
| 2021-06-22 | 2021-06-24 | 51 |
| 2021-06-24 | 2021-07-01 | 156 |
| 2022-12-26 | 2022-12-29 | 65 |
| 2024-12-28 | 2024-12-30 | 44 |
| 2025-11-19 | 2025-12-15 | 634 |
| 2026-07-15 | 2026-08-01 | 416 |
| 2026-08 to 09 | several stops of 1 to 5 days (7 periods) | 25 to 127 each |
| 2026-11-04 | 2026-11-27 (end of logs) | 561 |

Percentage of rows that are `running` (valid, fan on, flue warm): 2020 99.6, 2021 86.6, 2022 97.3, 2023 99.4,
2024 98.6, 2025 92.1, 2026 91.3. The thresholds (fan on at 150 rpm, running at 80 °C) are defaults; see `Thresholds`.

Two more things seen in passing:

- **The fan has little headroom in 2026.** The flow set point rose (median q 36 in 2024 and 2025, 43 in
  2026, 49.3 in Oct 2026) and the fan sat at 400 to 446 rpm against a 450 limit.
- The logged flow set point is not constant between years (about 38 in 2021 and 2022, 34 in 2023, 36 in
  2024 and 2025). Anything fitted across years must allow for it.

## 4. Weather (`tools/weather_vs_kiln.py`)

**Frequency: no, the weather is not at the control system's frequency.** `data/weather.db` is hourly
(ERA5 reanalysis, not a station at the kiln, see `weather-data.md`). The logs are one row per minute. So the logs
are averaged per hour (hours with fewer than 45 running minutes dropped) and compared at one-hour resolution.
Fast effects (gusts, passing clouds) cannot be seen. About 45,400 hours are compared, from 2021-07-02 on
(older q is on a different scale).

The flow is held at its set point by the PID, so it barely moves with weather. The fan speed moves instead.
What the data shows (figure: `project/weather-vs-kiln.png`):

1. **Daily pattern.** Ambient temperature goes from about 25 °C at night to 33.5 °C at 13:00 to 14:00. Fan rpm goes from about
   333 (09:00) to 343 (16:00), **+3 %**, peaking about 2.5 hours after the temperature. The flow stays at 37.2 through
   the day. The p1 and p2 readings fall about 3 Pa in the afternoon (134.4 to 131.0 for p1) while their difference stays at 27.9 Pa.
   Reading: warmer outdoor air weakens the chimney draught a little, and the fan makes it up. The lag fits
   thermal inertia of the stack.
2. **Within-day correlation with fan speed** (day mean removed): ambient temperature +0.25, humidity -0.24, surface
   pressure -0.23. With the season removed (month mean removed) it is weaker: +0.14, -0.12, -0.10.
3. **Wind moves p1 and p2 together, much less the flow.** Correlation of 100 m wind with p1 / p2 is 0.52 / 0.44 raw
   against 0.16 with their difference and with q. With the season removed it is 0.28 / 0.27 against 0.07 and 0.06. Both transmitters read
   gauge pressure against the room; wind changes the reference, not the pressure drop across the plate. The flow
   signal is not disturbed by wind. This is worth knowing for the Pi's design: use the **difference**.
4. **The weather explains little of the fan speed.** A fit of rpm on ambient temperature, humidity, pressure, 100 m wind, q and
   duct temperature has R² = 0.34, of which q and duct temperature alone give 0.29. One standard deviation
   changes rpm by 24 for q, 7 for pressure, 6 for humidity and 6 for wind (the fit also says -1 for ambient
   temperature, which contradicts the daily pattern because humidity and pressure share its variation; read the
   daily profile, not individual coefficients). The kiln's own state (fire, dampers, set point) dominates.
5. **Season.** Monthly average rpm runs from 278 (December) to 368 (September) and does not follow ambient temperature
   simply. It reflects the firing schedule and the set point of each year. No clean seasonal law can be claimed from six years of data.

Limits: ERA5 is a model fitted to observations (the grid is about 25 km and the point differs from the kiln by terrain),
the figures are correlations not causes, and the set point changed between years.

## 5. Open questions for the owner

1. Are the units above right (temp °C, p1 and p2 Pa gauge, firebox points °C)? Which sensor is `ExhaustTemp_Fan` against the LabVIEW RTD?
2. What changed in the flow formula before July 2021? Was there another change on about 2021-05-13?
3. Do the not-running periods in section 3 match what you remember (the November one is obvious)?
4. (Done 2026-12-06) `calc_pv` was changed to the legacy form with golden tests. Open: what scale did it have before July 2021 (item 2)?
5. Is there more DAQFactory data after 2026-03-25? The zip ends there.
