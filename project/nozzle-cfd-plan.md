# Nozzle CFD, stage 3 plan

Status: BUILT AND RUN 2026-12-12 on the owner's go-ahead (defaults used for the two open questions: uniform inlet with the validation case kept). Results: `project/nozzle-cfd-results.md`; code: `cfd/` (`cfd/README.md`). Steps 3a to 3e were run; 3f was partly run (mesh levels 80 to 40 mm and tap position; the 30 mm mesh crashed the WSL VM three times and the inlet-profile test was not run). Follows `project/nozzle-cfd.md` (stage 1 analysis and stage 2 install, commit 23fabc2).

## 1. Goal

Find the discharge coefficient `C` of the metal-duct nozzle from first principles, for the owner's 690 mm inside throat (the scan's 622.6 mm outline only as a sensitivity run), as a function of Reynolds number:

```
C = Q_cfd / Q_ideal        Q_ideal = A2 * E * sqrt(2 * dP / rho)      (dP = P1 - P2 at the tap positions)
```

What the result is used for (owner decisions, not made here):

- Compare `C` with the lumped factor `K` (11.8 or 15.0) from `tools/nozzle_analysis.py`. `K / C` is then the legacy unit scaling. A clean number there would be a clue to what the logged value means, and it may favour one throat value.
- A physics-based check of `calc_pv` and of the PLC fallback table. `calc_pv` itself is never changed by this work (legacy formula rule in `CLAUDE.md`).

## 2. Method (steady incompressible RANS)

- Solver: OpenFOAM 12, `foamRun -solver incompressibleFluid`, steady, k-omega SST with wall functions.
- Why incompressible is fair: throat velocity 7 to 12 m/s (Mach below 0.03) and dP about 15 to 50 Pa against 101 kPa, so density changes by under 0.05 %. `Q_ideal` is evaluated with the compressible formula from `nozzle_analysis.py`; the two agree to about 0.01 % here, so either is a valid reference.
- Fluid: hot flue gas at the logged mean temperature (about 140 degC). Kinematic viscosity from air as a stand-in (ASSUMED, as in stage 1; flue gas with CO2 and water vapour is close enough for Reynolds number purposes, `--molar-mass` can be varied).
- Flow direction: from the start face (u = 0) to the end (u = 6000). P1 (u about 3177) is in the contraction, P2 (u about 3676) in the throat, then the abrupt step back to the square near u 3860 to 3920.
- Boundaries: velocity inlet at u = 0, pressure outlet at u = 6000, no-slip walls with wall functions. Inlet turbulence from 5 % intensity and a hydraulic-diameter length scale.
- Flow rates: five points covering the logged range (Re about 1.4e5 to 3e5, throat velocity 6.5 to 12 m/s), plus one above and one below to see whether `C` varies with Re at all.

## 3. Steps

| Step | What | Output |
|---|---|---|
| 3a | Validate the method on a standard nozzle or venturi with a published `C` (axisymmetric wedge, same solver and mesh settings). Accept if CFD is within about 2 % of the standard's value (to be taken from the ISO 5167 formula, not from memory). | Method trusted, or settings fixed |
| 3b | Geometry builder: the flow domain (inside surface) from `tunnel.yaml`, with the throat outline as a parameter, as a closed STL with named inlet, outlet and wall patches. Inside = outline moved in by the wall thickness, as in `nozzle_analysis.py`. | `cfd/geometry.py`, STL per variant |
| 3c | Axisymmetric equivalent of the contraction, throat and step (circular sections only) for the 690 mm throat. Fast, used to pick mesh and turbulence settings. | `C(Re)` first estimate |
| 3d | Full 3D, clean tunnel: square to circle blend, throat, step back, no grille, plates or hole. `blockMesh` background mesh then `snappyHexMesh` with wall layers; about 2 to 6 million cells. | `C(Re)` per variant |
| 3e | Full 3D with the features: front corner plates, grille in the slot, rear corner plates, hole closed (as modelled). One run set, to see how much they change `C`. | Effect of features, in % |
| 3f | Sensitivity and mesh independence: three mesh levels (grid convergence index) on one operating point; uniform versus developed inlet profile; tap read at the point versus ring average; temperature. | Error bar on `C` |

Tap reading: taps are in the scan frame (`scan_studio/scan/taps.yaml`, both on walls: P1 on the top wall of the contraction, P2 on the throat wall). They are moved to the tunnel frame with the yaml's origin and projected onto the wall; pressure is averaged over a small disc (assumed 6 mm tap hole) and also over the whole ring at that station, to show how much the tap position matters. The scan's 2.5 degree turn is not applied (same as the model).

## 4. Files (all new, nothing existing changes)

- `cfd/geometry.py`: flow-domain STL from the tunnel spec and a throat outline.
- `cfd/case_template/`: OpenFOAM `system/`, `constant/`, `0/` files with placeholders.
- `cfd/run_case.py`: writes a case for one variant and flow rate, runs it in WSL (`wsl -d Ubuntu-24.04 -u root`, cases in the WSL home, not on `/mnt/c`), copies the tap pressures back.
- `cfd/postprocess.py`: tap pressures to `C`, `Re`, and the comparison with `K`.
- `cfd/README.md`: how to run, resources used.
- `tests/cfd/`: geometry builder (domain watertight, volume and areas match `nozzle_analysis.py`, patch names), case writer (dictionary values), post-processing on synthetic pressures. No test needs OpenFOAM or WSL, so they run on any machine; the WSL run itself is a manual step.
- `cfd/out/` for results, git-ignored (large). A small `project/nozzle-cfd-results.md` records the final numbers.
- `TODO.md`, `Claude_log.md` updated as usual.

Deployment model: all of this is dev-machine only. No device, PLC or Pi is touched, so there is no hardware impact and nothing to test on hardware.

## 5. Resources and time (estimates, to be confirmed on the first real run)

The laptop has 22 logical CPUs and 31 GB RAM; WSL 2 gets up to half the RAM by default (about 15 GB), enough for a 6 million cell case. Runs use OpenMPI with `decomposePar` (about 12 processes, run as root so `--allow-run-as-root` is needed). A 3D case at this size is expected to take tens of minutes to a few hours per operating point; the actual time is unknown until 3d runs. If it is too slow, step 3d uses fewer flow rates and 3e only one.

## 6. Risks

- **Inlet condition.** The real flow arrives from the brick tunnel with a profile we do not know. The grille and plates upstream help even it out; step 3f measures how much this moves `C`.
- **Steady RANS limits.** The step back after the throat sheds a separated flow. The throat tap is about 200 mm from the step, so the answer could depend on the turbulence model. If so, a transient (or second turbulence model) check is added.
- **Geometry fidelity.** The model is the scan plus the owner's numbers; the wall thickness is 5 mm (owner), the corner plates, grille and hole are partly assumed (see `tunnel.yaml`).
- **Real duct state.** Tar and ash deposits, weld beads and the 2.5 degree turn are not in the model, so `C` is for the clean, straight design and may differ on site.
- **The CFD answers `C` for one geometry; it does not give the legacy unit.** `K / C` is a hint, not proof.

## 7. Owner decisions

Answered 2026-12-12 (the original questions follow, with the answer first):

- **Throat:** 690 mm is the INSIDE diameter and is real. Main runs use it (outline 700 mm); the scan's 622.6 mm outline is one sensitivity run at most.
- **Gas:** incompressible. Temperature from the old logs: 139 degC median (5 to 95 %: 123 to 156 degC) over 3.16 million running minutes 2020 to 2026, so air-like properties at 139 degC (rho about 0.86 kg/m3, nu about 2.7e-5 m2/s). Pressure drop across P1 and P2 in the logs: median 27 Pa (5 to 95 %: 19 to 42 Pa), so the flow rates are chosen to cover about 10 to 55 Pa.
- **Features:** clean tunnel first (no corner plates, grille or access hole, and no deposits), the features once afterwards (3e).
- **Compute:** all CPU cores may be used. GPU and NPU: not used (OpenFOAM 12 is CPU-only; GPU offload is experimental and only helps the pressure solve; the NPU cannot run CFD). The RTX 1000 Ada is visible in WSL if that changes.
- **Inlet:** not answered yet; default is a uniform inlet with the sensitivity check in 3f.
- **Validation case:** owner not sure; recommended and kept in the plan (3a), because it is the only check that the set-up is unbiased. Say so if it should be dropped.

Original questions:

1. **Which throat value is the real flow diameter** (690 mm, the scan's 622.6 mm outline, or another)? Both are run either way; this decides which is reported first.
2. **Gas.** Use air properties at 140 degC, or give the flue gas composition (CO2, water vapour) and temperature?
3. **Features.** Is it enough to run the clean tunnel first and the features only once (3e)?
4. **Inlet.** Accept a uniform inlet with a sensitivity check, or can the brick tunnel upstream (900 x 980 inside) be added to the domain? That costs a longer domain and the unknown junction.
5. **Compute.** OK to use all cores for hours at a time on this laptop, or a limit?
6. **Validation case.** OK to use a standard ISA 1932 nozzle or classical Venturi for 3a?

## 8. Out of scope

Changing `calc_pv`, the config defaults, the PLC fallback table or the simulation's `plate_cd` model (separate owner decisions in `TODO.md`); simulating the brick tunnel, chimney or fan; transient or reacting flow.
