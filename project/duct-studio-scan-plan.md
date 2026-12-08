# Duct Studio: the Poly scan (plan and decisions)

> **2026-12-08:** the scan work moved out of Duct Studio into its own tool, `scan_studio/` (port 5004), with placement, P1 / P2 markers and tap areas. See `project/duct-studio-scan-taps-plan.md` and `scan_studio/README.md`. This file stays as the record of the first stage.

Date: 2026-12-07. Owner scanned the duct section that holds the venturi-type nozzle (Poly scan) and wants it to
(1) help build the flue in three.js, (2) give the cross-section area at any point, to understand the P1 and P2
readings, and (3) become a point cloud. Earlier related work: `scarn_process` (mesh to point cloud, PLY to AutoCAD).

## File format: decision

| Need | Format | Why |
|------|--------|-----|
| Mesh (viewing, sections, flue reference) | **GLB** | three.js loads it natively, textures inside, compact, trimesh reads it |
| Point cloud (real points) | **PLY or LAS** | keeps the raw scan points; the first has a three.js loader, the second opens in AutoCAD / CloudCompare |
| Fallback | OBJ (STL if colours are not needed) | plain and universal |
| Avoid | FBX, DAE, USDZ | trimesh cannot read FBX or USDZ; nothing they add is needed |

The existing `scarn_process/10_11_2026_cloud.*` files are 200k points **sampled from the mesh**, not the raw scan.

## What was built (all on the dev machine, no hardware)

- `duct_studio/scan.py`: load the mesh, convert to Duct Studio space (mm, Z up) using `scan/scan.yaml`
  (`units`, `up`, `offset_mm`), cut a plane and measure the closed outlines (area, holes, open gaps), build a GLB.
- `duct_studio/pointcloud.py`: area-weighted surface sampling with texture colours, writers for PLY, LAS, PTS, XYZ
  (adapted from `scarn_process/mesh2pcd_gui.py`; the Qt window and the AutoCAD DXF converter were not carried over).
- Server: `/api/scan`, `/api/scan/mesh.glb`, `/api/scan/points.<fmt>`, `/api/scan/section`.
- Page: the **Scan** panel (`static/js/scan.js`): ghost mesh, point cloud, cut with outline and area, pick by click,
  cloud download. Vendored three.js loaders: `GLTFLoader`, `PLYLoader` and their two helpers (r187).
- Tests: `tests/duct_studio/test_scan.py` (39), built on a synthetic hollow box so every area is known exactly.

## Findings on the real scan (`10_11_2026.glb`)

- 3.21 m x 1.55 m x 1.54 m in glTF axes (metres, Y up), 2 meshes, 33,039 triangles, not watertight, PBR texture.
- Each mesh alone gives open section lines; the two **together** close (so the loader joins them before cutting).
- Cut across the duct (plane x): 730,000 to 770,000 mm2 (about 0.73 to 0.77 m2, equivalent diameter 964 to 990 mm),
  one outline and no hole, at x = -500, 0 and 1000 mm. Beyond about x = 1000 mm two lines stay open (a gap).
- A single outline means one surface was scanned. **Not yet known whether it is the inside (flow area) or the outside
  of the duct**; this is the first thing to check against a known dimension.

## Open questions for the owner

1. Scale: check against a known length (plate bore, duct inside size).
2. Which surface does the scan show, the inside or the outside of the duct wall?
3. Where does the scan sit relative to `model/duct.yaml`? Set `offset_mm` (and `up`) in `scan/scan.yaml` once known.
4. A raw point cloud export from the scan app (PLY or LAS) would be better than sampling the mesh.
5. Nothing yet: a flow-area value in the flow calculation (`calc_pv` is a legacy formula, see `CLAUDE.md`) is a separate decision.

## Not done

- Placing the scan in the model automatically (no registration or alignment).
- Filling scan gaps; closing the open lines is left to the scan app.
- Loading a raw point cloud file (`scan/cloud.ply`) as the point cloud; today the cloud is always sampled from the mesh.

## Findings on the new scan (`07_12_2026.glb`, 2026-12-07; replaces `10_11_2026.glb` in `scan/scan.yaml`)

- 1.52 m x 1.51 m x 8.08 m, 4 meshes, 129,788 triangles. The long axis is **y in the spec frame** (glTF Z), so cut across the duct with axis `y`.
- Cuts across the duct at y = -3000 to 3000 mm give 0.54 to 1.20 m2 (equivalent diameter 775 to 1213 mm); most are 1.10 to 1.20 m2 (about 1.18 m). Several cuts show holes or extra outlines (the value at y = 1000 mm, 0.54 m2, is likely a gap or a fitting). Ends (|y| = 4000 mm) are only scan edges.
- This is larger than the old scan (0.73 to 0.77 m2), so it is probably another part of the duct or the outside surface. Scale and inside/outside are still unchecked (open questions 1 and 2). `up` and `offset_mm` unchanged.

## Cleaning the scan (2026-12-08)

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

