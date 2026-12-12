# Flow formula: legacy against geometry-based, with lookup tables

Status 2026-12-12. **Proposal and analysis only**: nothing in `fan-ctrl/`, the config defaults or the PLC memory map was changed, and
`calc_pv` still computes the legacy value. Numbers and plots come from `python -m tools.flow_compare` (the old logs, 3,158,288 running
minutes 2020 to 2026, are git-ignored; the PNG files in this folder are the output).
Where the geometry-based constants come from: `project/nozzle-cfd-results.md` and `project/nozzle-cfd-summary.md`.

## 1. In short

- Both formulas are the same compressible nozzle equation. On the logged minutes the legacy value divided by the geometry-based flow
  is **15.82 on every minute** (it does not change with pressure drop or temperature), so the two behave the same and one constant
  converts either into the other.
- The difference is what the number **means**. The geometry-based value is a flow in m3/s at the inlet condition. The legacy value is
  an index, 15.8 times larger, because of the `M = 89` and the `* 1000` in the old formula.
- So a lookup table for the new formula has the **same shape and the same temperature table** as the existing backup table
  (`hardware-overview.md` section 10.6.1). Only the H values are scaled down by 15.82.
- The geometry-based formula carries one extra uncertainty the legacy one does not: C = 0.72 is valid only for the P2 tap where the
  scan puts it (about +-10 % per 25 mm of tap position, `project/cfd-figures/cfd-04-wall-pressure-and-taps.png`).

## 2. The two formulas side by side

Both read gauge pressures in Pa and the temperature in degC. Both form `r = (P2 + 101325) / (P1 + 101325)` and `T1 = T + 273`.

| | Legacy (`fan-ctrl/calculation.py: calc_pv`, unchanged) | Geometry-based (proposed, not in the code) |
|---|---|---|
| Equation | `Q = c * a2 * sqrt( 2*z*R*T1/M * k/(k-1) * (r^(2/k) - r^((k+1)/k)) ) * 1000` | `Q = C * A2 * E * sqrt( 2*Z*R*T1/M * k/(k-1) * (r^(2/k) - r^((k+1)/k)) )` |
| Discharge coefficient | `c` = 0.7 (config, fitted long ago) | `C` = 0.72 (CFD, 690 mm inside throat) |
| Throat area | `a2` = 0.6096^2 = 0.3716 m2 | `A2` = 0.3739 m2 (690 mm inside, 5 mm wall) |
| Approach factor | none | `E = 1 / sqrt(1 - (A2/A1)^2)` = 1.102, `A1` = 0.8907 m2 |
| Compressibility `z` | 0.98128836 | 1.0 (ideal gas; at 139 degC and 100 kPa the difference is below 0.1 %) |
| Gas constant `R` | 8.3145 J/(mol K) | 8.314462618 J/(mol K) |
| Molar mass `M` | 89 (not a real gas mass) | 0.0295 kg/mol (assumed flue gas, air-like) |
| Isentropic exponent `k` | 1.4 | 1.4 |
| Factor `* 1000` | outside the root | none |
| Result | index, about 36 at the median | m3/s at the inlet condition, about 2.3 at the median |

The same two as code. Left: what runs today. Right: what the geometry-based version would be (a sketch for review; the module that
proves it is `tools/flow_compare.py: geometry_flow`).

```python
# today: fan-ctrl/calculation.py                          # proposed: same shape, other constants
def calc_pv(cfg, kiln_data):                              def calc_flow_m3s(cfg, kiln_data):
    t1 = kiln_data.t + KELVIN_OFFSET                          t1 = kiln_data.t + KELVIN_OFFSET
    p2by1 = (kiln_data.p2 + ATMOSPHERE_PA) / \                p2by1 = (kiln_data.p2 + ATMOSPHERE_PA) / \
            (kiln_data.p1 + ATMOSPHERE_PA)                            (kiln_data.p1 + ATMOSPHERE_PA)
    q = cfg.c * cfg.a2 * math.sqrt(                           approach = 1 / math.sqrt(1 - (cfg.a2 / cfg.a1) ** 2)
        (2 * cfg.z * cfg.r * t1 / cfg.m) *                    q = cfg.c * cfg.a2 * approach * math.sqrt(
        (cfg.k / (cfg.k - 1)) *                                   (2 * cfg.z * cfg.r * t1 / cfg.m) *
        (p2by1 ** (2 / cfg.k)                                     (cfg.k / (cfg.k - 1)) *
         - p2by1 ** ((cfg.k + 1) / cfg.k))) * 1000                (p2by1 ** (2 / cfg.k)
    return q                                                       - p2by1 ** ((cfg.k + 1) / cfg.k)))
                                                              return q          # m3/s
# constants: c 0.7, a2 0.3716, z 0.98128836,              # constants: c 0.72, a2 0.3739, a1 0.8907, z 1.0,
#            r 8.3145, m 89, k 1.4                        #            r 8.314462618, m 0.0295, k 1.4
```

What a change would touch if the owner chose it (none of this is done): a new `a1` config row and new defaults for `c`, `a2`, `z`, `r`,
`m`; the golden tests in `tests/fan_ctrl/test_calculation.py` (they pin the legacy value from real logged rows, so they would stay
as the legacy reference); the PID gains (they were tuned for values near 36, and the flow would be near 2.3); the HMI and
dashboard scaling; and the PLC fallback table (section 4 below). The cheaper alternative is to keep `calc_pv` as it is and show
`legacy / 15.82` as m3/s on the dashboard only.

## 3. The flow from both formulas

Same minutes of the old logs through both formulas. Sample grid, P1 = 131 Pa gauge:

| T (degC) | P1 - P2 (Pa) | legacy value | geometry-based (m3/s) | legacy / geometry |
|---|---|---|---|---|
| 100 | 15 | 26.15 | 1.654 | 15.82 |
| 100 | 27 | 35.09 | 2.218 | 15.82 |
| 100 | 45 | 45.29 | 2.864 | 15.82 |
| 139 | 15 | 27.49 | 1.738 | 15.82 |
| 139 | 20 | 31.74 | 2.007 | 15.82 |
| 139 | 27 | 36.88 | 2.331 | 15.82 |
| 139 | 35 | 41.98 | 2.654 | 15.82 |
| 139 | 45 | 47.60 | 3.010 | 15.82 |
| 180 | 15 | 28.82 | 1.822 | 15.82 |
| 180 | 27 | 38.67 | 2.445 | 15.82 |
| 180 | 45 | 49.92 | 3.156 | 15.82 |

![Flow against pressure drop, both formulas, and their ratio](flow-formula-curves.png)

The three panels use one y-axis each (the two formulas are in different units, so they are not drawn on one axis): geometry-based flow
in m3/s, the legacy value, and their ratio at 139 degC, which is flat at 15.82.

![The old logs through both formulas](flow-formula-logs.png)

Top left: the daily median of the geometry-based flow and of the legacy value divided by 15.82 lie on top of each other for six years.
Top right: the same 30,000 minutes plotted against each other form a straight line of slope 15.82. Bottom left: the reconstructed legacy
formula reproduces the logged `q` of the old system to better than 0.3 % on almost every minute (this is why `calc_pv` was rebuilt
this way, `project/kiln-log-data.md`). Bottom right: the lookup-table error of section 4.

The typical operating point (median of the logs: P1 - P2 = 26 to 27 Pa, T = 139 degC) is 36.9 on the legacy scale and **2.33 m3/s**
(8,400 m3/h at the inlet condition) on the geometry-based scale. The logged range of P1 - P2 (19 to 44 Pa) is 1.96 to 3.0 m3/s.

## 4. Lookup table for the geometry-based formula

The PLC fallback (`hardware-overview.md` section 10.6.1) is `Q = H(P1 - P2) * G(T)` with `APR(069)` piecewise-linear interpolation
(the end value is held outside the table), 12 points for H and 4 for G. The same layout is used here. H is the flow formula at
T = 140 degC and P1 = 131 Pa; G(T) = sqrt((T + 273) / 413), which is exact for both formulas because T is a plain multiplier inside the root.

| P1 - P2 (Pa) | 10 | 12.5 | 15 | 17.5 | 20 | 25 | 30 | 35 | 40 | 50 | 60 | 70 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **H geometry-based (m3/s)** | 1.4207 | 1.5884 | 1.7400 | 1.8794 | 2.0091 | 2.2462 | 2.4605 | 2.6576 | 2.8410 | 3.1762 | 3.4792 | 3.7577 |
| H geometry-based in legacy units (x 15.82) | 22.47 | 25.12 | 27.52 | 29.73 | 31.78 | 35.53 | 38.92 | 42.04 | 44.94 | 50.24 | 55.03 | 59.44 |
| H legacy (the existing table) | 22.47 | 25.12 | 27.52 | 29.73 | 31.78 | 35.53 | 38.92 | 42.04 | 44.94 | 50.24 | 55.03 | 59.44 |

| T (degC) | 80 | 140 | 200 | 260 |
|---|---|---|---|---|
| G (both formulas) | 0.9245 | 1.0000 | 1.0702 | 1.1360 |

The middle row equals the last row: scaled by 15.82 the new table is the existing backup table, so **the PLC table does not need to change
if the PID keeps working in legacy units**. If the PID moves to m3/s, load the first row instead, and the PID setpoint and gains
change by the same factor (about 1/15.8).

Example: 30 Pa at 200 degC gives 2.4605 * 1.0702 = **2.633 m3/s** (the existing table: 38.92 * 1.0702 = 41.65 in legacy units, and 41.65 / 15.82 = 2.633).

Accuracy of each table against its own formula, on the 3,154,834 logged minutes that fall inside the table (the other 3,454 minutes are
outside 10 to 70 Pa or 80 to 260 degC, where the PLC holds the end value):

| Table | median error | 99 % of minutes within | worst |
|---|---|---|---|
| legacy | 0.085 % | 0.195 % | 0.251 % |
| geometry-based | 0.093 % | 0.201 % | 0.250 % |

These are calculation errors of the table only (the right-hand histogram in the log figure above). Sensor error comes on top: 0.5 Pa at a
26 Pa drop moves Q by about 1 %.

## 5. What to take from it

1. **Numerically the two formulas do not differ in behaviour**, only in scale (15.82) and meaning. A new table is the old one divided by 15.82.
2. **The honest difference is in the absolute value.** The legacy index is calibrated to the plant history the PID gains were tuned on; the geometry-based
   m3/s is physically meaningful but its C depends on the P2 tap position. Until the real tap position is measured, treat the m3/s value
   as good to about +-10 %, and the relative behaviour as exact.
3. **Decision for the owner** (not made here): keep the legacy value in the control loop and PLC table, and add the m3/s figure for
   display only; or move everything to m3/s and retune. The first needs no change to the PLC memory map and keeps the golden tests meaningful.

## 6. Files

| File | What |
|---|---|
| `tools/flow_compare.py` | the geometry-based formula (`geometry_flow`), table building (`build_tables`, `table_flow`), error replay, the two plots; run `python -m tools.flow_compare` |
| `tools/legacy_flow.py` | the legacy formula as a numpy reference (existing) |
| `project/flow-formula-curves.png`, `project/flow-formula-logs.png` | the two figures above |
