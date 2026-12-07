# Scan Studio

A local tool (not part of the control system) to work with the Poly scan of the metal duct: view it, place it,
mark the **P1** and **P2** pressure taps, measure the cross-section at each, and extract a clean duct model.
It is separate from Duct Studio (the duct builder); the extracted model is meant to be added there later.

```bash
python -m scan_studio        # http://127.0.0.1:5004
python -m pytest tests/scan_studio
```

Put the scan (GLB, OBJ, STL, PLY ...) in `scan_studio/scan/`. The files are git-ignored; only `scan.yaml` is tracked.

## What you do in the page

| Panel | |
|---|---|
| View | mesh and point-cloud on/off, opacity, Top / Front / Side / Iso |
| Place the scan | **Drag to move** (Shift-drag = up and down), nudge buttons (1 / 10 / 100 mm), turn about the vertical, reset. Saved in `scan.yaml`; the scan turns about its own centre |
| Pressure taps | **Mark P1** / **Mark P2**, then click the scan. Saved in `taps.yaml`. The area is measured at once; **Download report (CSV)** |
| Single cut | one plane across X, Y or Z: area and outline |
| Extracted model | **Extract model**: stations along the duct with fitted outlines, shown as a loft; **Download scan_model.json** |
| Point cloud file | LAS, PLY, PTS or XYZ, in model millimetres (Z up) |

Place the scan first, then mark: markers are stored in the model frame (the same as `duct_studio/model/duct.yaml`),
and are measured again whenever the scan moves.

## How the area at a tap is measured

The scan shows the **outside** of the metal duct, so a cut gives the **outer** area; the **flow area** is that outline
shrunk inward by `wall_mm` (default 5, a placeholder: measure it).

1. The plane is square to the cut direction (Y by default, or the fitted duct axis) through the marker.
2. Five planes are cut (the marker's and 25 and 50 mm either side); the **median** is reported with the spread, so one
   fitting or weld bead cannot move the answer. A spread over 3 % gives a warning.
3. A point-cloud slab (20 mm thick, the piece of the scan joined to the marker, concave hull) is the cross-check.
   More than 3 % apart gives a warning. If the mesh cut finds no closed outline (a gap in the scan), the slab is used.
4. If the scan holds the inside surface too, the measured inside area is used instead of the wall offset.

This only reports areas. Using one in the flow calculation (`calc_pv` is a legacy formula) is the owner's decision.

## The extracted model

`Extract model` cuts every N mm (default 100) along the duct, fits each cut to a rectangle or circle when it is
(97 % fill), else keeps the simplified outline, and writes `out/scan_model.json`: length, the size, outer and flow area
at every station, where P1 and P2 are, and one 64-point `ring` per station. `static/js/scan_model.js` lofts the rings
into a three.js group (`buildScanModel(model)`; model millimetres, Z up). It needs no scan mesh, so the JSON plus that
one file is what Duct Studio will need.

## Files

`scan.py` (loading, placement, taps, areas), `extract.py` (the model), `pointcloud.py` (sampling, LAS / PLY / PTS / XYZ),
`server.py` (routes), `static/` (page, `viewer.js`, `scan_model.js`). All geometry is in Python; the page only draws.
API: `/api/scan`, `/api/scan/mesh.glb`, `/points.<fmt>`, `/section`, `POST /move`, `/placement`, `/wall`,
`GET|PUT /taps`, `/taps/report[.csv]`, `POST /extract`, `GET /model.json`.
