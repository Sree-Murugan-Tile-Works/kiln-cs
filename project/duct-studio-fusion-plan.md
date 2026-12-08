# Duct Studio: Fusion 360 export of the whole model, then flow simulation

Written 2026-12-08. Owner: "lets start with fusion work", "make it as a plan with multi commit plan and execute".

## Phase A: Fusion 360 (this work)

The script from `duct_studio/fusion_export.py` rebuilds the brick parts. It does not build the imported metal duct, and
it has only ever run against a mock of the Fusion API.

| Stage (one commit) | What | Files |
|---|---|---|
| A1 | This plan | `project/duct-studio-fusion-plan.md`, `TODO.md` |
| A2 | Create components already in place (moving them afterwards can be undone by a parametric design) | `fusion_template.py` |
| A3 | The metal duct as build steps, checked against the viewer's geometry | `fusion_metal.py`, `imports.py`, `fusion_export.py`, tests |
| A4 | The script builds them: shell with throat and grille slot, grille, corner plates, access cover, P1 / P2 circles | `fusion_template.py`, tests |
| A5 | Docs, task list and log, full test suite | `duct_studio/README.md`, `TODO.md`, `Claude_log.md` |

Choices:
- Cross-sections follow `scan_studio/model/tunnel.yaml`, as the viewer does: the outline is the OUTSIDE of the metal and
  the inside is 5 mm smaller all round.
- Metal duct sizes are drawn as numbers, not linked to Fusion user parameters. Change the yaml and export again.
- Shell, grille, plates, cover and taps are separate components, so a cut or join cannot reach another one's bodies.

Not in this phase: the opening where the flue enters the tapered chimney (not cut today); STEP export.

**Status 2026-12-08:** A1 to A5 built and committed on branch `duct-fusion-metal`. Run in real Fusion the same day through its MCP server:
all components built, 177 timeline items, none unhealthy. The owner still has to check the model itself.

Done when the owner agrees the Fusion model matches the real duct.

## Phase B: flow simulation (later, needs its own go-ahead)

CFD (OpenFOAM under WSL) of the metal duct with grille, plates and throat plus a straight inlet run; results drawn in
Duct Studio. Check: simulated P1 - P2 against logged values.

Tap areas (owner, 2026-12-08):
- **P1** (3177 mm along the metal duct, in the narrowing square): use the scan's section.
- **P2** (3676 mm, in the throat): the scan's section there is not good. Either refine it, or use the owner's own figure,
  a 690 mm circle. The 690 circle is the starting choice. (For comparison, the scan's flow area measured at P2 was
  0.307 m2, and at P1 0.926 m2.)

Open questions:
1. Is 690 mm the inside (flow) diameter or the outside? The model draws it as the outside (inside 680, 0.363 m2). As the
   inside it is 0.374 m2, within 0.6 % of the `a2` = 0.6096^2 = 0.372 m2 that the old logs fix for `calc_pv`.
2. How does the 1060 mm metal duct join the 900 x 980 brick tunnel and flue?
3. CFD of the metal duct only, or the whole path; may WSL and OpenFOAM be installed?

Changing an area used by `calc_pv` is a recalibration decision for the owner; nothing here changes it.
