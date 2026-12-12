# cfd: nozzle CFD for the metal tunnel

Dev-machine tool (not part of the control system). It finds the discharge coefficient `C` of the flow-measuring nozzle (the
narrowed metal duct) with OpenFOAM, so that `Q = C * A2 * E * sqrt(2 * dP / rho)` can be checked against the legacy flow value.
Plan: `project/nozzle-cfd-plan.md`; background and install: `project/nozzle-cfd.md`; results: `project/nozzle-cfd-results.md`.

## What is here

| File | Role |
|---|---|
| `geometry.py` | The flow domain: inside surface of the tunnel from `scan_studio/model/tunnel.yaml` (outline minus the 5 mm wall), closed STL with patches `inlet`, `outlet`, `walls`; tap positions in the tunnel frame; areas at the taps; optional corner plates and grille as obstacles |
| `profiles.py` | Radius profiles for the axisymmetric wedge cases: the validation Venturi and the tunnel as an equivalent round nozzle |
| `case.py` | Writes OpenFOAM 12 cases: steady incompressible SIMPLEC, k-omega SST, wall functions, uniform velocity inlet, pressure outlet |
| `wsl.py` | Copies a case into WSL (`/root/kiln-cfd/`), runs its `Allrun`, copies the samples and logs back |
| `postprocess.py` | Wall-pressure samples at the P1 and P2 taps to `C` |
| `run_case.py` | Command line: `validation`, `axisym`, `tunnel`, `collect` |
| `fields.py`, `figures.py` | Plane files (VTK) from the finished case and the six figures |

## Run

From the project root, virtualenv active, Windows with WSL (Ubuntu-24.04, OpenFOAM 12 in `/opt/openfoam12`):

```
python -m cfd.run_case validation              # step 3a, classical Venturi, three Reynolds numbers (about 4 min each)
python -m cfd.run_case axisym                  # step 3c, equivalent round nozzle, five flows
python -m cfd.run_case tunnel                  # step 3d, full 3D clean tunnel, three flows (about 30 min each on 12 cores)
python -m cfd.run_case tunnel --obstacles      # step 3e, with corner plates and flow grille
python -m cfd.run_case tunnel --cell-mm 30     # finer background mesh (wall cells are a quarter of it)
python -m cfd.run_case tunnel --prepare-only   # write the case folders only, no WSL needed
```

```
python -m cfd.figures --sample              # cut the planes from the main case in WSL (once), then draw the six figures
python -m cfd.figures                       # redraw the figures into project/cfd-figures/ (no WSL needed after the planes exist)
```

`fields.py` reads the plane files, `figures.py` draws the figures (explained in `project/nozzle-cfd-summary.md`).

Cases are written to `cfd/out/<name>/` (git-ignored). The mesh and fields stay in WSL; only `postProcessing/` and `log.*` come back.
Results go to `cfd/out/results_<kind>.json`. Tests (`pytest tests/cfd`) need neither WSL nor OpenFOAM.

## How `C` is found

The solver works with p / rho, so the wall-pressure difference between the P1 and P2 taps is already `dP / rho`:

```
E = 1 / sqrt(1 - (A2/A1)^2)        C = Q / ( A2 * E * sqrt(2 * (P1 - P2)) )
```

`A1` and `A2` are the inside flow areas at the two taps. `P1`, `P2` are the mean of the last 200 iterations of the pressure sampled at
the tap positions (`C tap`), and as a check the mean of 8 wall points around each tap's ring (`C ring`).

## Settings and assumptions

- Throat: 690 mm INSIDE diameter (owner), 5 mm wall, so the outline is 700 mm. The tunnel YAML still holds 690 as an outline; the
  geometry builder replaces it, the YAML is not changed.
- Gas: incompressible, air-like viscosity at 139 degC (median of the old logs), nu about 2.7e-5 m2/s.
- Inlet: uniform velocity, 5 % turbulence intensity, length scale 7 % of the hydraulic diameter. Outlet: fixed pressure.
- Mesh: `snappyHexMesh` from a 40 mm background, two refinement levels at the walls (10 mm cells), no prism layers (wall functions
  with a first cell centre about 5 mm from the wall, y+ about 70).
- Not in the model: corner plates, grille, service hole and slot (unless `--obstacles`), deposits, weld beads, the scan's 2.5 degree
  turn, and the brick tunnel upstream.
- The taps come from `scan_studio/scan/taps.yaml` (git-ignored); they are moved to the tunnel frame and snapped to the nearest wall.
- Validation Venturi values (C = 0.995, +-1 %, convergent 21 degrees, divergent 7.5 degrees, taps at 0.5 D and 0.5 d) were written
  from memory of ISO 5167-4. Check them against the standard before quoting the validation.
