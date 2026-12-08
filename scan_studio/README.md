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

## Cleaning the scan

`python -m scan_studio.clean` (`clean.py`) writes `scan/<name>_clean.glb` beside the original, which stays untouched;
`--use` also points `scan.yaml` at it. Steps: merge the meshes and weld vertices closer than 1 mm; drop loose pieces
below 1 % of the largest piece's area; fill holes outlined by up to 24 edges (a fan to the centre; bigger gaps are
unscanned areas and stay open); light Taubin smoothing (5 rounds, no shrinking). Options: `--weld-mm`, `--debris`,
`--max-hole-edges`, `--smooth`. Only geometry is written, so the cleaned file has no texture.

Real scan (`07_12_2026.glb`, 2026-12-08): 437 pieces and 19,260 open edges became 1 piece and 1,114 open edges
(the four meshes were mostly separated by seams, so welding did most of the work); 1,400 debris triangles removed; no
hole of 24 edges or fewer was left (the smallest remaining outline has 25 edges, the largest about 317: the cut ends).
Tap areas before / after: P1 943,501 / 943,620 mm2 outer, P2 318,014 / 317,702 mm2, the cut at y = 750 mm 1,098,360 /
1,098,860 mm2, all within 0.1 %. The 8 to 10 % spread between planes at the taps is unchanged, so it comes from the
shape (a fitting or a gap), not from scan noise.

## The clean tunnel model

`model/tunnel.yaml` holds the owner's numbers for the metal tunnel (1060 square, 190 mm grille slot, angle strips in the
corners, access opening, square to a 1030 circle to a 690 circle); each value says whether it is the owner's, read from
the scan, or ASSUMED. `tunnel.py` checks the yaml and builds the surface in Python (the outer shell with the openings
left out, the strips, the attach points, tunnel frame: origin on the centre line at the start face, y along the tunnel);
`GET /api/scan/tunnel.json` serves it and `static/js/tunnel_model.js` (`buildTunnelModel`, `overlayOnScan`) only draws it,
so that file is what Duct Studio takes to attach the tunnel at a tunnel opening (`userData.attach` gives both end faces).
`python -m scan_studio.analyse` (or the panel's "Analyse against the scan") cuts the scan every 20 mm along the tunnel,
reads the slot gap, the end of the square, the circles, the throat, the step back, the centre line and the bumps on the
sides, and prints each next to the yaml value (`out/tunnel_analysis.json`). The scan shows the outside only, so it
cannot confirm the corner plates.

## Files

`scan.py` (loading, placement, taps, areas), `extract.py` (the model), `clean.py` (debris, welding, holes, smoothing), `tunnel.py` + `model/tunnel.yaml` (the clean tunnel), `analyse.py` (scan against the yaml), `pointcloud.py` (sampling, LAS / PLY / PTS / XYZ),
`server.py` (routes), `static/` (page, `viewer.js`, `scan_model.js`). All geometry is in Python; the page only draws.
API: `/api/scan`, `/api/scan/mesh.glb`, `/points.<fmt>`, `/section`, `POST /move`, `/placement`, `/wall`,
`GET|PUT /taps`, `/taps/report[.csv]`, `POST /extract`, `GET /model.json`.

**Rear plates and flow grille.** `tunnel.yaml` also has `rear_strips` (plates at given distances after a reference point, `from_u` plus `offsets`) and `grille` (`cells`, `cell`, `divider`, `height`; it fills the slot). Both are drawn with the corner plates.
