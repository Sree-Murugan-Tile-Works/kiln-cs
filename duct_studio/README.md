# Duct Studio

A local web tool for building the 3D model of the kiln exhaust duct together with Claude.
Plan and decisions: `project/duct-studio-plan.md`.

## Run

```bash
# from the project root, virtualenv active
python -m duct_studio          # http://127.0.0.1:5003
python -m pytest tests/duct_studio
```

## What you can do

| Area | How |
|------|-----|
| Look around | drag = orbit, right drag / middle = pan, wheel = zoom, double-click = centre on that point; view buttons Iso/Front/Back/Left/Right/Top/Bottom |
| View cube | the cube in the corner of the 3D view follows the camera: click a face, edge or corner to look from there, drag it to orbit, arrows turn 45 degrees, the house button returns to Iso |
| Orbit | **Orbit** (key `O`) turns the model slowly around the vertical axis; the slider sets the speed; touching the view stops it |
| Screen layout | click a panel title to fold it (remembered); **Parts** / **Chat** (keys `[` and `]`) hide the side panels; drag the dividers to resize (double-click resets); **Views below** puts the top and side views under the 3D view; **Fold all** |
| Three views | 3D, top and side (orthographic, zoom and pan each); "3D only" hides the others |
| See inside | Section cut per axis (slider or typed mm, flip side), "Half section", x-ray per material, **Enter duct** to fly along the flow path (drag to look, W/S or arrows to move) |
| Select | click a face or an edge (shift = add, Alt = the face behind); **Pick: both / faces / edges** limits it; the right panel shows part, material, area, centre, normal (edges: length, the two faces, end points) |
| Sketch on a face | select one flat face, **New sketch**, pick line / polyline / rect / circle, click to place points (snap step in mm), edit numbers in the list; saved to `model/sketches.yaml` |
| Measure | **Measure**, click two points (they snap to corners), **Save** to keep it as a dimension in `model/annotations.yaml` |
| Chat | type in the Chat box; faces, sketch, view and a screenshot go along (tick boxes) |
| History | every change to `model/duct.yaml` is snapshotted with a summary; **restore** puts a version back |
| Labels | Display panel: switch dimension labels for part sizes, openings and measurements on and off; labels that would overlap are moved apart |
| Export | **Fusion script** and **OBJ mesh** in the toolbar |
| Scan | the **Scan** panel shows the Poly scan of the duct section (mesh and point cloud), cuts it anywhere and reports the cross-section area; see below |

## The model: `model/duct.yaml`

It starts **empty**. Describe parts in the chat, or add them to the file. (`tests/duct_studio/data/sample_duct.yaml` is a made-up duct used only by the tests.)

Millimetres, Z up. Dimensions shown in the views and the table are the **inside** sizes. Parts are `round_tube` or `rect_tube` with `origin` (centre of the start face), `axis`
(`+x` ... `-z`), `length`, size: inside (`inside: [w, d]`, or `bore` for round) or outside (`size` / `od`), plus `inside_end` / `size_end` / `od_end` for tapers, `wall`
(0 = solid; `bore` instead of `wall` for a plate) and `material` (`metal` / `brick`).
Face ids are `part/face`: `outer`, `inner`, `end_start`, `end_end` for round parts; `outer_+y`, `inner_-z` ...
for rectangular parts. Edit the file by hand or ask Claude; the open page reloads itself and keeps your view.

**Arched tunnel** (`kind: arch_tube`, runs horizontally: axis `+x`/`-x`/`+y`/`-y`): straight sides and a flat floor with a half-circle on top, given by its INSIDE width and total inside height (the arch included, so the sides are `height - width/2` tall) and the wall, which is also the floor thickness. `origin` is the centre of the start face at the **inside floor level**. Faces: `outer_-z`, `outer_+x`/`outer_-x` (or `+y`/`-y`), `outer_arch`, the same four `inner_...`, `end_start`, `end_end`.

```yaml
  - id: tunnel
    kind: arch_tube
    material: brick
    origin: [0, 0, 0]
    axis: "+y"
    length: 12230
    inside: [900, 980]     # width, total height (arch radius = width / 2 = 450)
    wall: 150
```

**Floor and heights:** `floor_z: <mm>` is the Z of the floor; the table lists each part's `bottom above floor` and `top above floor`, and the grid is drawn at the floor.

**Openings** (a rectangular hole through a vertical wall of a hollow, untapered `rect_tube`; one per wall):

```yaml
openings:
  - id: tunnel_opening
    part: brick_track
    wall: "+y"            # direction the wall faces: +x -x +y -y
    width: 830
    center: 0             # along the wall from the part's centre line (toward +x for +y/-y walls, +y for +x/-x walls)
    bottom: 0             # height of the lower edge above the floor (0 = reaches the floor, a notch)
    height_inner: 950     # top edge above the floor on the inside face
    height_outer: 930     # ... on the outside face (leave out for a straight hole; the draft follows from the difference)
```

The hole has faces of its own: `opening_<id>_left`, `_right`, `_top` (and `_bottom` when `bottom` is above the floor), and its width, heights and depth are drawn and listed in mm (the draft angle appears in the table only).

## The scan: `scan/`

The scanned duct section (orifice plate and its surroundings) lives in `duct_studio/scan/` (the files are git-ignored, `scan.yaml` is tracked). Put a mesh there (**GLB recommended**; OBJ, STL, PLY, DAE and glTF also load; FBX and USDZ do not, convert them to GLB first). `scan.yaml`:

```yaml
file: 10_11_2026.glb     # default: the first mesh file in the folder
units: m                 # units of the file: m, cm or mm
up: y                    # y for glTF, z for most CAD / OBJ files
offset_mm: [0, 0, 0]     # shift to line the scan up with model/duct.yaml (Duct Studio space: mm, Z up)
```

In the **Scan** panel: show or hide the mesh (opacity slider) and a **point cloud** (sampled on the scan surface; the count is adjustable), **Cut** along x, y or z at a position in mm (or **Pick**, then click the scan in the 3D view) to see the outline and the **cross-section area** (mm2 and m2, equivalent round diameter), and **Download cloud** as LAS, PLY, PTS or XYZ (for AutoCAD / ReCap and other tools).

The area is the sum of the **closed** outlines the cut makes; holes are subtracted. If the scan has a gap, the cut line stays open, the panel warns, and the area reads low. The cut only tells you the area of the surface that was scanned: whether that surface is the inside of the duct (the flow area for P1/P2) or the outside depends on how the scan was taken, so check one known size first. The point cloud is **sampled from the mesh**, not the raw scan points; export a raw point cloud from the scan app (PLY or LAS) if you need the real points.

API (all in millimetres): `GET /api/scan`, `/api/scan/mesh.glb`, `/api/scan/points.<ply|las|pts|xyz>?n=200000`, `/api/scan/section?axis=x&at=1000`. The code is `scan.py` (load, convert, section) and `pointcloud.py` (sampling and writers); `pointcloud.py` is adapted from the owner's `scarn_process` project.

## Talking to Claude

The chat box writes to `state/chat.jsonl`. In Claude Code, run the watcher so messages arrive:

```bash
python -m duct_studio.chat watch          # prints each new message with its selection, sketch, view, screenshot path
python -m duct_studio.chat reply "text"   # appears in the chat panel
python -m duct_studio.chat unread         # messages without an answer yet
```

## Fusion 360

1. Download the script (toolbar **Fusion script**, or `python -m duct_studio.fusion_export --out duct_fusion360.py`).
2. In Fusion: Utilities > Add-Ins > Scripts and Add-Ins > **+** > Create script, replace the file's text, open an empty design (modelling orientation Z up), run it.
3. It creates user parameters (`chimney_length`, `duct_1_od`, ...), one component per part (extrude, or loft for tapers, wall as a cut) and the saved sketches. Warnings come up in the final message box.

The script is tested here against a mock of the Fusion API, not against Fusion itself. First run in Fusion is the real test: report any message it shows.
