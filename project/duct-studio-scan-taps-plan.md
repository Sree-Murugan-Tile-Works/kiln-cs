# Duct Studio scan: place the scan, mark P1 and P2, measure the cross-section at each tap

Status: **built 2026-12-08** as the separate tool `scan_studio/` (not inside Duct Studio; see `scan_studio/README.md`). Changes from this plan: a concave hull (ratio 0.07) in the slab cross-check, 20 mm slab and 150 mm link (a convex hull overstated the real duct by 4 to 10 %), and the extracted model (`extract.py`, `scan_model.js`). Builds on `project/duct-studio-scan-plan.md` (the scan panel, committed in fc0f5de).
Hardware impact: none (dev machine only; the scan file never enters git).

## Goal

1. View the scan and **move it** (translate, rotate about the vertical) until it lines up with the duct model.
2. **Mark P1 and P2** (the upstream and downstream pressure taps) by clicking the scan.
3. At each marker, **extract the cross-section area** and report it.

## Facts that shape the design

- The scan is the **metal duct, scanned from outside**, so a cut gives the **outer** area. The flow area is smaller by the
  wall: `wall_mm` = **5 mm** for now (owner's value, to be measured). Insulation or cladding, if any, is not allowed for.
- The duct is a long run (about 6.2 m, long axis y in Duct Studio space). Taps, flanges and the scan gaps make single cuts
  unreliable (the current scan reads 0.54 to 1.20 m2 along its length; one cut is a gap or a fitting).
- `calc_pv` is a legacy formula: this tool only **reports** areas. Using one in the flow calculation is a separate owner decision.

## Recommended way to slice the area

1. **Plane:** perpendicular to the **duct axis**, through the marker. Default axis is the long axis (y); an option fits the axis
   from the cloud (principal direction of the scan points) for a scan that is not square to the model.
2. **Primary method: exact mesh section** (the existing `section()` cut, generalised to any plane). It is the true outline of the
   triangles, with no sampling error.
3. **Robust reading: five planes** at the marker and at +-25 and +-50 mm along the axis. Report the **median** and the spread
   (min to max). A tap fitting or a weld bead at one plane then cannot move the answer; a large spread is a warning.
4. **Cross-check: point-cloud slab.** Take the sampled points within +-5 mm of the plane, keep the cluster joined to the marker
   (links under 60 mm, so a neighbouring structure is ignored), take the hull and measure it. If it disagrees with the mesh cut
   by more than 2 %, flag it. This is also the path for a raw PLY/LAS cloud later, which has no mesh to cut.
5. **Gaps:** if the mesh cut has open lines (a gap in the scan), do not trust it: fall back to the slab hull and say so.
6. **Flow area:** shrink the outer outline inward by `wall_mm` (an exact inward offset with mitred corners, so a rectangle
   loses 5 mm on every side) and report both: outer area, flow area, equivalent round diameter.
7. Report **P1, P2, the distance between them along the axis**, and the **P2/P1 flow-area ratio**.

## Work packages

**A. Placement** (`scan.py`, `server.py`, `scan.js`, panel)
- New `scan.yaml` keys: `rotate_deg` (about the vertical, through the scan centre) and `wall_mm` (default 5).
- `POST /api/scan/placement` composes a move (dx, dy, dz, rotation) into `offset_mm` and `rotate_deg` and rewrites `scan.yaml`.
- Panel: numeric fields, nudge buttons (1, 10, 100 mm), a **Move** mode to drag the scan with the mouse in the 3D view
  (camera orbit suspended while it is on), preview in the browser, **Apply** saves it. Reset button.

**B. Markers** (`scan.py`, `server.py`, `scan.js`, panel)
- Buttons **Mark P1** and **Mark P2**: the next click on the scan sets the point (mm, model frame). Coloured spheres, drag to adjust,
  clear. Saved in `duct_studio/scan/taps.yaml` (git-ignored with the scan data). Markers are stored in the model frame:
  place the scan first, then mark.
- `GET/PUT /api/scan/taps`.

**C. Measure** (`scan.py`, `server.py`, `scan.js`, panel)
- `tap_area(scan, point, axis, wall_mm)` implementing the recommendation above; `GET /api/scan/tap-area?tap=p1|p2`.
- Panel result per tap: outer area, flow area, equivalent diameter, spread, method used, warnings. Outline drawn in the 3D view.
- `GET /api/scan/taps/report.csv` and a download link.

**D. Tests** (`tests/duct_studio/test_taps.py`, synthetic hollow box with known areas; the real scan never enters the tests)
- Placement: composing a rotation plus translation moves the box by exactly that; config validation.
- Area: outer 150,000 mm2 and flow area 142,100 mm2 for a 300 x 500 box with 5 mm wall; median over five planes ignores a bump
  at one plane; a stray second box in the same slab is ignored; a gap falls back to the hull and warns; a marker off the scan
  gives a clear error; the fitted axis on a turned box matches the known one.
- API round trips and bad input; one browser test that marks a tap and reads its area.

## Files

Changed: `duct_studio/scan.py`, `duct_studio/server.py`, `duct_studio/static/js/scan.js`, scan panel in `static/index.html`,
`static/style.css`, `duct_studio/README.md`, `duct_studio/scan/scan.yaml`. New: `tests/duct_studio/test_taps.py`.
`index.html` and `style.css` are shared with the layout session (`kiln-cs-60`); commit scan hunks separately.

## Open questions for the owner

1. Wall thickness: 5 mm is a placeholder. Measure it, and say if there is insulation or cladding on the scan.
2. Are P1 and P2 taps on the duct wall itself (one marker each) or on pipes that come off it?
3. Does the area belong at the tap, or at the orifice plate bore (the value the flow equation really uses)?
   If the plate bore, a marker for the plate is a better third point.
4. Is a raw point cloud (PLY or LAS) available from the scan app? It would replace the sampled cloud in the slab check.
5. Order of build: A (placement), B (markers), C (measure) is the suggested order; each is testable on its own.
