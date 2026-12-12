# Nozzle CFD results (stage 3)

The long version with figures and a step-by-step account is `project/nozzle-cfd-summary.md`; the legacy against geometry-based formula
comparison is `project/flow-formula-comparison.md`.

Run 2026-12-12 with OpenFOAM 12 in WSL (steady incompressible RANS, k-omega SST, wall functions) following `project/nozzle-cfd-plan.md`.
Code and how to repeat it: `cfd/README.md` (`python -m cfd.run_case collect` rebuilds every table below from the case folders).
Inputs: 690 mm INSIDE throat (owner), 5 mm wall, gas at 139 degC from the old logs (nu = 2.7e-5 m2/s), P1 / P2 positions from
`scan_studio/scan/taps.yaml`. `calc_pv` is not touched.

## 1. Answer

For the clean metal tunnel as modelled, the nozzle's discharge coefficient is **C = 0.72** (0.722 at the P1 / P2 taps, 0.727 when the
pressure is averaged all round each tap's ring), and it does **not change with flow** over the logged range (throat Reynolds number
1.4e5 to 3.0e5: 0.7219, 0.7217, 0.7209). The flow equation for the measuring element is

```
Q = C * A2 * E * sqrt( 2 * (P1 - P2) / rho )        C = 0.72,  A2 = 0.3739 m2 (690 mm inside),  E = 1 / sqrt(1 - (A2/A1)^2) = 1.102,  A1 = 0.8907 m2
```

with `rho` the gas density at the inlet condition (0.87 kg/m3 at 139 degC and 29.5 g/mol), `Q` in m3/s at that condition. Over the logged
pressure drops that gives 1.96 m3/s at 19 Pa, 2.34 m3/s at 27 Pa (the median) and 2.92 m3/s at 42 Pa.

**The result is only as good as the P2 tap position, and that position is the weak point.** The P2 tap (scan, u = 3676 mm) is 16 mm
inside the start of the throat, exactly where the wall pressure is lowest (the flow has not yet filled the throat: a vena contracta
after the steep 25 degree contraction). Section 6 shows C changing by about 10 % for a 25 mm move of the tap. Treat 0.72 as
"for a tap at the scan position"; a tap 50 mm further on would give about 0.85.

## 2. Validation (step 3a)

Classical Venturi, D = 200 mm, beta = 0.65, machined convergent, axisymmetric, same solver and settings:

| Re on D | Re on throat | C (CFD) | published | difference |
|---|---|---|---|---|
| 2.0e5 | 3.1e5 | 0.9769 | 0.995 | -1.8 % |
| 3.5e5 | 5.4e5 | 0.9786 | 0.995 | -1.65 % |
| 5.0e5 | 7.7e5 | 0.9795 | 0.995 | -1.6 % |

Mesh at 3.5e5: coarse 0.9773, medium 0.9786, fine 0.9810 (-1.4 %). So the set-up reads about 1.5 % low on a known nozzle: inside the 2 %
acceptance set in the plan, but outside the standard's own +-1 %. Read the nozzle results as C = 0.72 with a method bias of about
+1.5 % (true C perhaps 0.73), not more precisely. The reference values (0.995, 21 and 7.5 degrees, tap positions) were written from
memory of ISO 5167-4 and the standard is not in the repo: check them before treating the validation as final.

## 3. Equivalent round nozzle (step 3c)

The tunnel as a round duct with the same flow area at every station (5 degree wedge, about 18 thousand cells):

| Q m3/s | Re throat | C at the taps |
|---|---|---|
| 2.0 | 1.38e5 | 0.7499 |
| 2.8 | 1.93e5 | 0.7496 |
| 3.6 | 2.48e5 | 0.7491 |
| 4.4 | 3.03e5 | 0.7488 |
| 5.2 | 3.59e5 | 0.7485 |

Flat with Reynolds number, 4 % above the 3D value (the 3D duct has the square-to-round blend and the offset throat).

## 4. Full 3D clean tunnel (step 3d)

About 1.0 million cells (40 mm background, 10 mm at the walls), 1500 iterations, 12 cores, about 30 minutes each. Pressures are the
mean of the last 200 iterations; "spread" is their standard deviation over that window (iteration-to-iteration wobble of dP).

| Q m3/s | Re throat | dP/rho m2/s2 | spread | C at taps | C ring average |
|---|---|---|---|---|---|
| 2.0 | 1.38e5 | 22.6 | 1.4 % | 0.7219 | 0.7277 |
| 3.2 | 2.21e5 | 57.9 | 1.0 % | 0.7217 | 0.7270 |
| 4.4 | 3.03e5 | 109.8 | 1.2 % | 0.7209 | 0.7263 |

## 5. Corner plates and flow grille (step 3e)

One run at 3.2 m3/s with the four front and two rear groups of corner plates and the grille in the slot as extra walls: C = 0.7188
(clean 0.7217), -0.4 %. They do not matter for C at this level (the service hole is closed in the model and not tested).

## 6. Sensitivity (step 3f)

**Mesh** at 3.2 m3/s (background cell size, wall cells a quarter of it):

| Background | Cells | C at the taps | C ring |
|---|---|---|---|
| 80 mm | 0.24 million | 0.7381 | 0.7329 |
| 60 mm | 0.46 million | 0.7128 | 0.7176 |
| 50 mm | 0.74 million | 0.7131 | 0.7142 |
| 40 mm (used) | 1.00 million | 0.7217 | 0.7270 |

This is not a clean convergence (0.738, 0.713, 0.713, 0.722): the three finest meshes agree within 1.3 %, so the mesh adds about
+-1.5 % to C. Nothing finer than 40 mm was obtained: three attempts at 30 mm (2.4 million cells) ended when the WSL virtual machine shut
down during `snappyHexMesh`'s snap stage (peak memory only about 4 GB, no OpenFOAM error), cause not found. Together with the
iteration-to-iteration spread of dP (1 %) and the validation bias (+1.5 %) this puts C at 0.72 +-0.02 for the tap position as modelled.

**Where the taps are** (3.2 m3/s, 40 mm mesh; the wall pressure along the line of each tap):

| P2 moved to u = | 3650 | 3675 | 3700 | 3725 | 3750 | 3775 | 3825 to 3900 |
|---|---|---|---|---|---|---|---|
| C | 0.79 | 0.71 | 0.85 | 0.88 | 0.90 | 0.89 | 1.00 to 1.01 |

The throat starts at 3660 and its flat part ends at 3800; the step back to the square follows. The P2 tap (3676) is at the pressure
minimum. Moving P1 matters less: C is 0.739 at 2900, 0.729 at 3100, 0.722 at the tap (3177), 0.700 at 3300 and 0.681 at 3400, so a
+-50 mm error in P1 is worth about +-1 %. The scan gives tap positions to perhaps a few centimetres, so the P2 uncertainty alone is
about +-10 % in C.

**Not run** (listed in the plan, not done): a developed or swirling inlet profile (the model starts from a uniform inlet; the grille
and plates, which change C by only 0.4 %, suggest the effect is small but this is not proof); a second turbulence model or a
transient run for the separated flow behind the throat; the real wall shape (the model's contraction is the straight blend of
`tunnel.yaml`; a rounded or sharp-edged real throat entrance changes where the pressure minimum is).

## 7. What this says about the legacy formula

- `config.py` has `a2 = 0.6096**2 = 0.3716 m2`. The 690 mm inside throat is 0.3739 m2, **0.6 % more**. So the legacy `a2` is the throat
  area, not an orifice-plate hole.
- `config.py` has `c = 0.7`. The CFD gives 0.72 (about 0.73 after the validation bias). The legacy `c` therefore looks like a real
  discharge coefficient of this nozzle that was fitted long ago, not an orifice-plate value. This is an inference from two close
  numbers, not a proof.
- The legacy formula has no approach factor (`E` = 1.10 here) and uses `M = 89` and a `* 1000`, so its numbers are not in m3/s.
  From stage 1 the logged flow is `K` = 11.40 times the ideal flow in m3/s; with `C` = 0.72 the logged value is **15.8 times the true
  flow in m3/s** (the median logged value 36 corresponds to about 2.3 m3/s at 139 degC, 8,200 m3/h). 15.8 is not a clean unit
  factor, so the legacy unit is still unexplained.
- No change to `calc_pv`, the PLC lookup table or the config defaults is proposed here. If the owner wants flow in m3/s, the equation
  in section 1 is the physics-based replacement, subject to the tap-position caveat.

### Legacy formula against the geometry-based formula

Both are the compressible nozzle equation; at these speeds the geometry-based form
`Q = C * A2 * E * sqrt(2 * (P1 - P2) / rho)` agrees with the compressible form to about 0.03 %, so the structure is the same and the
difference is in the constants and what they mean.

| | Legacy `calc_pv` (`config.py`) | From geometry and CFD |
|---|---|---|
| Formula | `c * a2 * 1000 * sqrt(2*Z*R*T1/M * k/(k-1) * (r^(2/k) - r^((k+1)/k)))` | `C * A2 * E * sqrt(2 * (P1 - P2) / rho)` |
| Throat area | `a2` = 0.6096^2 = 0.3716 m2 | A2 = 0.3739 m2 (690 mm inside); legacy is 0.6 % less |
| Discharge coefficient | `c` = 0.7, fitted | C = 0.72 (0.795 with E included) |
| Approach factor E | none (inside `c`) | 1.102 (beta = 0.648) |
| Molar mass | M = 89 | about 29.5 g/mol (assumed flue gas) |
| Factor 1000 | outside the root | none |
| Pressures | gauge Pa + 101325 Pa | the same |
| Temperature | degC + 273 | degC + 273 (273.15 is the same to 0.1 %) |
| Output | an index, not m3/s | m3/s at the inlet condition |
| Origin | tuned about 20 years ago to give the desired values | geometry, physics and CFD |

Net effect: the logged value is about 15.8 times the true flow in m3/s (the 1000 and M = 89 together scale by about 18; `c` against
C times E, and `a2` against A2, bring the rest). The legacy `a2` and `c` are close to the real throat area and coefficient, so the
difference is mostly units and M, not the physics (an inference from close numbers, not a proof). Both formulas depend on the P2 tap
position the same way; the legacy `c` was fitted with the tap where it really is, the CFD value only matches if the model's tap is
at the real position. The pre-2021-07 scale of the old logs (`project/kiln-log-data.md` section 1) is a separate open question that
this work does not explain.

## 8. Limits

- Clean, straight design geometry from the scan model: no deposits, weld beads, rounding of the throat entrance, or the scan's 2.5
  degree turn.
- Steady RANS with wall functions (first cell centre about 5 mm from the wall, y+ about 70) behind a sharp contraction: the pressure
  minimum at the throat entrance is the least certain part of the result.
- Uniform inlet; the brick tunnel upstream is not modelled.
- Incompressible, air-like viscosity; flue gas composition not known (the Reynolds range is wide and C is flat in it, so this is
  a minor point).
- Validation bias about -1.5 % and the validation reference values are from memory.

## 9. For the owner

1. **Measure the P2 tap position on the real duct** (distance from the throat start, and from the step back), and whether the throat
   entrance is sharp or rounded. This is the largest uncertainty in C.
2. If the tap can be moved, a position in the flat part of the throat (about 3725 to 3775 mm in the model, 65 to 115 mm after
   its start) reads a steadier pressure than the pressure minimum at the entrance (between 3725 and 3775 a 25 mm move changes C by 2 % or
   less, against 10 % or more at the entrance); that would change the calibration, so it is the owner's call.
3. Decide whether the validation case reference needs checking against ISO 5167-4 (a copy is needed).
4. Decide whether to use this result for anything: a sanity check of the legacy numbers, an m3/s display, or the PLC fallback table.
