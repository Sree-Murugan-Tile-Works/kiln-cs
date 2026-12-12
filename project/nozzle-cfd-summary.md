# Nozzle CFD: what was done and what it shows

Date 2026-12-12. Written for the owner and the team to read without having followed the work. The shorter, table-only version is
`project/nozzle-cfd-results.md`; the plan it followed is `project/nozzle-cfd-plan.md`; how to repeat it is `cfd/README.md`.
All figures are in `project/cfd-figures/` and are produced by `python -m cfd.figures` from the finished runs.

## 1. The answer on one page

**Question.** The flow element of the kiln exhaust is the narrowed metal duct (a venturi-type nozzle, no orifice plate). Can the flow
formula be derived from its geometry? The geometry gives the two areas, but not the discharge coefficient C, the one number that says
how much of the ideal flow the real nozzle passes. So the flow through the real 3D shape was simulated to find C.

**Result.**

| | |
|---|---|
| Discharge coefficient C | **0.72** (0.722 at the taps, 0.727 averaged round each tap ring) |
| Does C change with flow? | **No.** 0.7219 / 0.7217 / 0.7209 at 2.0 / 3.2 / 4.4 m3/s |
| Flow equation | `Q = 0.72 * A2 * E * sqrt(2 * (P1 - P2) / rho)`, A2 = 0.3739 m2, E = 1.102, rho = 0.87 kg/m3 (139 degC) |
| At the logged pressure drops | 1.96 m3/s at 19 Pa, **2.34 m3/s at the median 27 Pa**, 2.92 m3/s at 42 Pa |
| Method uncertainty | about +-0.02 in C (mesh +-1.5 %, run-to-run 1 %, validation bias +1.5 %) |
| Largest uncertainty | **where the P2 tap really is**: C changes about 10 % for a 25 mm move |
| Corner plates and flow grille | change C by only 0.4 % |

**What matters most.** The P2 tap in the scan sits 16 mm inside the start of the throat, right where the wall pressure is lowest. The
CFD shows the pressure at that spot is about 30 Pa below the pressure in the middle of the duct (about -34 Pa at the wall, -2 Pa in the core), so the tap reads a local dip. The
result is only as good as the tap position, and measuring the real position (and whether the throat entrance is sharp or rounded) is the
single most useful thing the owner can do next.

**Against the legacy formula.** The legacy `a2` (0.3716 m2) is the real throat area to 0.6 %, and the legacy `c` (0.7) is close to the
CFD value, so the legacy constants look like a real fitted nozzle, with M = 89 and the factor 1000 making the logged number 15.8 times
the flow in m3/s. Details and the lookup table for the new formula: `project/flow-formula-comparison.md`.

## 2. What was done, step by step

The work is a chain. Each link is code in `cfd/`, and each can be repeated.

### 2.1 Inputs

| Input | Value | Where from |
|---|---|---|
| Tunnel shape | 6 m long. Square 1050 mm inside, a contraction to a round throat, a flat throat from u = 3660 to 3800 mm, a step back to the square | `scan_studio/model/tunnel.yaml` (from the scan and the owner's numbers) |
| Throat size | **690 mm inside** (owner: "690 is the inside diameter"), so the metal outline is 700 mm with a 5 mm wall | owner, 2026-12-12 |
| Tap positions | P1 at u = 3177 mm (in the contraction), P2 at u = 3676 mm (16 mm into the throat), both on the wall | the Poly scan, `scan_studio/scan/taps.yaml` (git-ignored) |
| Gas | air-like, temperature 139 degC, kinematic viscosity 2.7e-5 m2/s, density 0.87 kg/m3 | median exhaust temperature of 3.16 million logged minutes (5 to 95 %: 123 to 156 degC) |
| Flow | 2.0, 3.2 and 4.4 m3/s (the logged pressure drops correspond to 2.0 to 2.9) | derived from the logs |
| Compressibility | none: the flow is treated as incompressible (throat speed 7 to 12 m/s is Mach 0.02 to 0.03) | owner's decision |

### 2.2 Tools

OpenFOAM 12 (the OpenFOAM Foundation's open-source CFD program) on Ubuntu 24.04 under WSL 2 on the Windows laptop. About 12 of the 22
processor threads were used. The graphics card and NPU were not used: OpenFOAM runs on the CPU only. The Python in `cfd/` writes the
cases, starts them in WSL, reads the results back and draws the figures, so a run is repeatable from one command.

### 2.3 The geometry (figure 1)

`cfd/geometry.py` cuts the flow space out of the tunnel model: at every 100 mm along the tunnel (more where the shape changes) it
finds the inside outline (the outside moved in by the 5 mm wall) and joins them into one closed surface, written as an STL file with
three named faces: inlet, outlet and walls. The volume is 6.213 m3. Two simplified geometries were also built:

- **Equivalent round nozzle**: a round duct with the same flow area at every station, run as a thin 5 degree slice (an
  axisymmetric "wedge"), about 18 thousand cells. Fast, but it has no square-to-round blend and no off-centre throat.
- **Classical Venturi** (200 mm pipe, beta 0.65, machined convergent): used only to check the method against a published value.

![Geometry](cfd-figures/cfd-01-geometry.png)

*How to read figure 1.* (a) The flow area along the tunnel: 1.10 m2 in the square duct, falling through the contraction to 0.374 m2 in
the throat, then a step back up. The orange lines are the two taps. (b) The real cross-sections as scanned: square, the blend, the
round throat (slightly off-centre), the square again. (c) The equivalent round nozzle used for the fast runs. (d) The Venturi used for
validation.

### 2.4 The mesh

The flow space is cut into small cells and the equations are solved in each. `blockMesh` makes a uniform box of cells (40 mm for the
main runs), `snappyHexMesh` splits the cells at the walls into 10 mm cells (two refinement levels) and fits them to the surface.
Result: about **1.0 million cells** for the main case. Four mesh sizes were run (80, 60, 50, 40 mm background, 0.24 to 1.0 million cells)
to see how much the answer depends on the mesh (section 4.4). No boundary-layer cells were added: the wall is handled by wall functions (below).

### 2.5 The physics set-up

| Item | Setting |
|---|---|
| Equations | steady incompressible RANS (Reynolds-averaged: the turbulence is modelled, not resolved) |
| Turbulence model | k-omega SST with standard wall functions |
| Inlet | uniform velocity Q / inlet area (2.9 m/s at 3.2 m3/s), turbulence intensity 5 % |
| Outlet | pressure fixed at 0 (so all pressures are gauge against the outlet) |
| Walls | no slip |
| Solver | `foamRun -solver incompressibleFluid`, SIMPLE with the consistent option; U in second order (`linearUpwindV`), turbulence in first order |
| Iterations | 1500 (3D, about 30 minutes on 12 cores), 3000 (axisymmetric, minutes) |
| Pressure samples | the wall pressure at the P1 and P2 taps, at eight points round each tap ring, and along a wall line, every 10 iterations |

### 2.6 How C is computed from the result

The CFD gives the pressure at each tap. With P1 - P2 averaged over the last 200 iterations (the plain average removes the small
iteration-to-iteration wobble):

```
C = Q / ( A2 * E * sqrt( 2 * (P1 - P2) / rho ) )         E = 1 / sqrt(1 - (A2/A1)^2),  A1, A2 = flow areas at the P1 and P2 taps
```

The solver works with pressure divided by density (m2/s2); the figures multiply by rho = 0.87 kg/m3 to show Pa.

### 2.7 The run list

| Step | What | Cases | Result |
|---|---|---|---|
| 3a | Validation on a classical Venturi | 3 Reynolds numbers, 3 meshes | 1.4 to 1.8 % below the published value |
| 3c | Equivalent round nozzle | 5 flows, 2.0 to 5.2 m3/s | C 0.750 to 0.7485, flat |
| 3d | Real 3D tunnel, clean | 3 flows | C 0.722, flat |
| 3e | With corner plates and grille | 1 flow | C 0.7188 (-0.4 %) |
| 3f | Sensitivity | mesh 80/60/50/40 mm; tap position (wall lines) | +-1.5 % mesh; about 10 % per 25 mm of P2 position |

## 3. What the simulation looks like

### 3.1 The flow field (figure 2)

![Flow field](cfd-figures/cfd-02-flow-field.png)

*How to read figure 2.* All three panels are the main case, 3.2 m3/s. (a) Speed on a plane through the throat centre, side view; the
taps are on the top wall. The air enters at 2.9 m/s, speeds up through the contraction, and leaves the throat as a **jet at 8 to 11 m/s**
that carries on down the tunnel. (b) Pressure (Pa, outlet = 0), zoomed on the nozzle. The upstream side is at about +20 Pa; the pressure
falls through the contraction and the throat is at about -5 to -35 Pa. The lowest values are in a thin strip at the wall just inside
the throat, where the P2 tap sits. (c) Speed seen from above. Behind the step back to the square, slow air at the edges forms a wake
on both sides of the jet.

### 3.2 Cross-sections (figure 3)

![Cross-sections](cfd-figures/cfd-03-cross-sections.png)

*How to read figure 3.* Five cuts across the tunnel, speed on top (one common scale) and pressure below (each with its own scale).
Inlet: nearly uniform. At the **P1 section** the pressure is 17 to 20 Pa across the section and highest at the edges. At the **P2 section**
the speed is highest near the walls and the pressure ranges from about **-34 Pa at the wall to -2 Pa in the middle**: the air is still
being squeezed inward, so the wall (where the tap is) sees a much lower pressure than the core. A tap measures the wall value, which is
why the result depends so strongly on where exactly it is. In the throat section (3.73 m) the spread is smaller (-16 to -4 Pa). At
5 m the jet has spread into a star-shaped core.

### 3.3 Pressure along the wall and the tap position (figure 4)

![Wall pressure and tap sensitivity](cfd-figures/cfd-04-wall-pressure-and-taps.png)

*How to read figure 4.* (a) Wall pressure along the line of each tap, with the taps marked. It is flat at about +19 Pa upstream,
falls steeply through the contraction, and has a **sharp minimum of about -34 Pa exactly at the P2 tap**, then recovers a little. (b)
The flow area at the same stations. (c) The most important graph in this report. If the P2 tap were at another position (with P1 fixed),
C would be: 0.79 at 25 mm before, **0.71 at the scan position**, 0.85 at 25 mm after, 0.9 at 75 mm after, and about 1.0 beyond the
throat. A few centimetres of error in the tap position changes C by about 10 % (C rises because a tap moved down the throat reads a
smaller pressure drop). (d) The same for P1, a gentler effect: C is 0.739 at u = 2900 mm and 0.700 at 3300; a 50 mm error is about 1 %.

## 4. How far to trust it

### 4.1 Solver convergence (figure 5)

![Convergence](cfd-figures/cfd-05-convergence.png)

*How to read figure 5.* (a) The residuals of the 3D case (the equations' remaining error, normalised). They fall by more than an order of magnitude
in the first 100 iterations and then wobble around 0.5 to 2 %: a normal outcome for this kind of flow, which has separation behind the
step and never settles perfectly. (b) C computed from the tap pressures during the run, for all three flows. It reaches 0.72 within about
100 iterations and wobbles within about +-2 % for the rest, so the plain average over the last 200 iterations (grey band) is a good
estimate. (c) The axisymmetric case converges fully (residuals 1e-6 to 1e-8).

### 4.2 Validation on a known nozzle

A classical Venturi, whose C is published (0.995 +-1 %), was run with the same program and settings: C = 0.977 to 0.981, **1.4 to
1.8 % low**. That is inside the 2 % set in the plan, but outside the standard's own +-1 %. So the method may read about 1.5 % low.
The reference values were written from memory of ISO 5167-4 (the standard is not in the repo): check them before treating this as
final. See figure 6, panel d.

### 4.3 The results (figure 6)

![Results](cfd-figures/cfd-06-results.png)

*How to read figure 6.* (a) C against flow for the round-nozzle model (0.750) and the real 3D shape (0.722); both are flat, and the
corner plates and grille (black diamond) barely move it. The logged range (blue band) lies in the flat part. (b) The pressure drop
P1 - P2 against flow follows the expected square law (the dotted curve is dP proportional to Q squared through the middle point):
20, 50 and 96 Pa at 2.0, 3.2 and 4.4 m3/s. (c) Mesh sensitivity. (d) Validation, with the published band.

### 4.4 Mesh sensitivity

| Background cell | Cells | C at the taps |
|---|---|---|
| 80 mm | 0.24 million | 0.7381 |
| 60 mm | 0.46 million | 0.7128 |
| 50 mm | 0.74 million | 0.7131 |
| 40 mm (used) | 1.00 million | 0.7217 |

It does not converge neatly: the 80 mm mesh is too coarse, and the three finest meshes agree within 1.3 %. So the mesh contributes about
+-1.5 %. Nothing finer than 40 mm was obtained: three attempts at 30 mm (2.4 million cells) shut the WSL virtual machine down during
meshing, with no error message and only 4 GB of memory in use; the cause was not found.

### 4.5 The uncertainty in one table

| Source | Size | Comment |
|---|---|---|
| Mesh | +-1.5 % | four meshes, 80 to 40 mm |
| Iteration-to-iteration wobble | 1 % | spread of dP over the averaging window |
| Method bias (validation) | +1.5 % (CFD reads low) | true C perhaps 0.73 |
| Corner plates, grille | -0.4 % | one run |
| **P2 tap position** | **+-10 % per 25 mm** | not a CFD error: an input that is not known well enough |
| Wall shape (rounded or sharp throat entrance) | not tested | changes where the pressure minimum is |
| Inlet profile (developed, swirling) | not tested | the model starts from a uniform inlet |

C = 0.72 +-0.02 for the tap position as modelled; the tap position dominates everything else.

## 5. What was not done

- A rounded throat entrance, a developed or swirling inlet profile, a second turbulence model or a transient run for the separated
  flow behind the step, the service hole open.
- A mesh finer than 40 mm (the 30 mm run crashed the virtual machine).
- Any change to `calc_pv`, the PLC table, the config defaults or the dashboard: `calc_pv` is a legacy empirical formula and stays as it is.
- The validation reference values were not checked against the standard itself.

## 6. What the owner can do with this

1. **Measure the real P2 tap position** (distance from the start of the throat) and whether the throat entrance is sharp or rounded.
   Then re-run: the tap position is one number in `cfd/` and the 3D case takes 30 minutes.
2. Decide what C = 0.72 is for: a display of flow in m3/s next to the legacy value (cheap, no control change), or a replacement of the
   legacy formula (changes PID units and gains). See `project/flow-formula-comparison.md`, which also has the matching lookup table.
3. Change the throat in `scan_studio/model/tunnel.yaml` from 690 to 700 (the outline) when the Duct Studio model is next touched.

## 7. How to repeat it

```bash
source .venv/Scripts/activate
python -m cfd.run_case tunnel --flows 3.2          # one 3D case (about 30 min on 12 cores; needs WSL with OpenFOAM 12)
python -m cfd.run_case collect                     # rebuild cfd/out/results_all.json from the finished case folders
python -m cfd.figures --sample                     # cut the planes from the main case (once), then draw all six figures
python -m cfd.figures                              # redraw the figures
```

The case folders (`cfd/out/`, 139 MB) are git-ignored. The mesh and fields are in WSL under `/root/kiln-cfd/<case>`.

## 8. Words used

| Term | Meaning |
|---|---|
| Discharge coefficient C | the flow the real nozzle passes as a fraction of the ideal (frictionless) flow for the same pressure drop; here 0.72 |
| Beta | throat diameter over upstream diameter, here 0.648 (square root of A2 / A1) |
| E, approach factor | corrects for the air already moving at the upstream tap, 1.102 here |
| Reynolds number | speed times size over viscosity; the ratio of inertia to viscosity. Here 1.4e5 to 3.0e5, in the range where C does not change |
| RANS, k-omega SST | the standard engineering way to model turbulence without resolving every eddy |
| Wall function | a formula that stands in for the thin layer of air at the wall, so the mesh need not resolve it |
| Vena contracta | the narrowest point of the flow, which is a little inside the throat entrance: the air has not yet filled the pipe, so the wall pressure there is the lowest |
| Mesh | the small cells the flow space is cut into |
| Residual | what is left of the equation's error after an iteration; falling residuals mean the solution is settling |
