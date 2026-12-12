# Nozzle flow from geometry, and the CFD set-up

Status: stage 1 (analysis script), stage 2 (WSL + OpenFOAM install) and stage 3 (the CFD runs, `cfd/`) done on 2026-12-12. Stage 3 plan: `project/nozzle-cfd-plan.md`; results: `project/nozzle-cfd-results.md` (C = 0.72, flat with flow, very sensitive to the P2 tap position).

## 1. Why

The flow element is a non-standard venturi-type nozzle: the narrowed metal duct, no plate. `calc_pv` is the legacy LabVIEW formula and is not touched here. The question was: what can the geometry alone tell us about the flow equation?

## 2. The derivation

Steady, adiabatic, isentropic flow of an ideal gas between the P1 tap (1) and the throat tap (2), with `r = P2/P1` (absolute pressures), `beta^2 = A2/A1`:

```
Q_ideal = A2 * E * sqrt( 2 * Z*R*T1/M * k/(k-1) * ( r^(2/k) - r^((k+1)/k) ) )
E       = 1 / sqrt(1 - beta^4 * r^(2/k))                 (approach-velocity factor)
Q       = C * Q_ideal                                     (C: discharge coefficient)
```

This is a volumetric flow at the inlet condition: the mass-flow form has `p1*rho1 = p1^2*M/(Z*R*T1)` under the root, and dividing by `rho1` leaves `Z*R*T1/M`. That is exactly the legacy `calc_pv` structure, so the legacy formula is the same equation without `E` (absorbed into the fitted `c`) and with its own constants.

Geometry fixes `A1`, `A2`, `beta` and `E`. It does not fix `C` (contraction shape, roughness, Reynolds number, velocity profile and tap placement), nor the flue gas `k`, `M`, `Z`.

## 3. The script

`python -m tools.nozzle_analysis [--molar-mass 0.0295] [--k 1.4] [--json out.json]` (tests: `tests/tools/test_nozzle_analysis.py`).

It reads `scan_studio/model/tunnel.yaml`, the tap positions (`scan_studio/scan/taps.yaml`, git-ignored) and the scan's throat outline (`scan_studio/out/tunnel_analysis.json`, git-ignored), takes the inside flow area at each tap (outline minus the 5 mm wall), and compares `Q_ideal` with the 12 logged rows in `tests/fan_ctrl/golden_flow_points.csv`.

Two throat variants: the owner's 690 mm INSIDE (flow) diameter, which is real (owner, 2026-12-12; outline 700 mm with the 5 mm wall), and for comparison the scan's 622.6 mm outline (inside 612.5 mm). `tunnel.yaml` still writes 690 as an outline; it is not changed here because it would change the Duct Studio model, see `TODO.md`.

Result (flue gas assumed k = 1.4, M = 29.5 g/mol, Z = 1; ASSUMED, not measured):

| | owner 690 inside | scan 622.6 outline |
|---|---|---|
| inside throat diameter | 689.9 mm | 612.5 mm |
| A1 at P1 (u = 3177 mm, in the contraction) | 0.891 m2 | 0.891 m2 |
| A2 at P2 (u = 3676 mm, in the throat) | 0.374 m2 | 0.295 m2 |
| beta | 0.648 | 0.575 |
| E | 1.102 | 1.060 |
| K = q_logged / Q_ideal | 11.40 (11.39 to 11.42) | 15.04 (15.02 to 15.07) |
| throat velocity over the 12 rows | 7.0 to 11.8 m/s | 6.7 to 11.4 m/s |
| throat Reynolds number | 1.7e5 to 3.1e5 | 1.4e5 to 2.6e5 |

What this says:

- **K is the lumped "unit scaling x C" and cannot be split from the logs.** The legacy formula has the same shape as `Q_ideal`, so K is flat to 0.3 %. The logged number is about 11 to 15 times the ideal volumetric flow in m3/s, which matches no simple unit (L/s would need C of about 0.012). The legacy value is best read as a calibrated index, as `CLAUDE.md` already says.
- **The throat size matters:** the two variants differ by 32 % in K. The owner has settled it: 690 mm inside is real, so the scan's 622.6 mm outline (the scan reads low, possibly because of deposits or scan loss) is kept only as a sensitivity case.
- P1 sits in the contraction, not in the straight square, so `A1` is the local area there (0.891 m2), not the straight-duct area. The corner plates, grille and the scan's 2.5 degree turn are not in these areas.
- The flow is turbulent (Re above 1e5) and slow (Mach below 0.04), so an incompressible steady RANS CFD is a fair model for C.

## 4. WSL and OpenFOAM install (stage 2)

Done on 2026-12-12 on the Windows 11 laptop (31 GB RAM, 22 logical CPUs, 288 GB free on C:):

1. `wsl --install -d Ubuntu-24.04 --no-launch` installed Ubuntu 24.04.5 LTS under WSL 2 (distribution name `Ubuntu-24.04`). No user account was created, so commands run as root: `wsl -d Ubuntu-24.04 -u root`.
2. Ubuntu's own `openfoam` package is v1912 (2019), too old, so OpenFOAM 12 came from the OpenFOAM Foundation's apt repository (`http://dl.openfoam.org/ubuntu`, its signing key saved to `/etc/apt/trusted.gpg.d/openfoam.asc`): `apt-get install openfoam12`. It installs to `/opt/openfoam12` (about 600 MB).
3. Use it with `source /opt/openfoam12/etc/bashrc` (not added to any profile yet). Tools found: `blockMesh`, `snappyHexMesh`, `foamRun`, `simpleFoam`, `foamToVTK`.
4. Verified by running the `incompressibleFluid/pitzDaily` tutorial: copy it from `$FOAM_TUTORIALS`, run `./Allrun` (meshes with `blockMesh`, then `foamRun`); it ended normally at 0.3 s. In OpenFOAM 12 the tutorial's mesh dictionary is under `$FOAM_TUTORIALS/resources`, so a bare `blockMesh` in the copied case fails; the `Allrun` script knows the path.
5. Windows files are visible in WSL under `/mnt/c/...`. Run cases in the WSL home (not on `/mnt/c`), which is much faster.

Not installed: ParaView or any viewer (pressure at the taps can be read with `foamToVTK` or `postProcess`), `gmsh`. Nothing in the repo depends on WSL; the analysis script and all tests run on Windows alone.

## 5. Stage 3, the CFD case (done, see `project/nozzle-cfd-results.md`)

The original outline, kept for the record:

Export the tunnel model to STL, mesh with `snappyHexMesh`, run `simpleFoam` with k-omega SST at several flow rates, read the pressure at the P1 and P2 tap positions, and report C against Reynolds number for both throat variants. First a simplified axisymmetric version to check the set-up, then the full 3D tunnel. Open: whether to include the grille, corner plates and access hole; the step back to the square after the throat sets where the outlet may be placed.
