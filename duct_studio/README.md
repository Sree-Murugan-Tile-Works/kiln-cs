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

A hole can also be cut through the side of an `arch_tube` (a branch joining the tunnel): `part` is the tunnel, `wall` is one of its two sides (`+x`/`-x` for a tunnel along y), `width` runs along the tunnel, `center` is measured from the tunnel's start face, `bottom` is above the floor, and `height_inner` is the one height (the hole is cut straight through, so `height_outer` must be equal or left out). It may be taller than the straight side and then cuts into the arch; it must end below the top of the arch. Its faces are `opening_<id>_left`, `_right` (along the tunnel), `_top` and `_bottom`.

## Imports: the metal tunnel

`imports:` in `model/duct.yaml` places a ready-made model on the end face of a part. The one source today is
`scan_tunnel`, the clean metal tunnel from Scan Studio (`scan_studio/model/tunnel.yaml`, 1060 mm square, 6000 mm long, with the
grille slot, the circular access hole, the corner strips and the square to circle to 690 circle throat):

    imports:
      - id: metal_tunnel
        source: scan_tunnel
        attach: {part: tunnel, end: end}   # its start face sits on this end face of a horizontal part, and it runs away from it
        offset: [0, 0, 0]                  # extra shift in mm (x, y, z) after attaching

`duct_studio/imports.py` turns the model about Z and moves it in Python; the page draws the finished positions with Scan
Studio's `tunnel_model.js` (served at `/shared/tunnel_model.js`). It sits with the inside of its floor on `floor_z`. These are
assumptions until the owner says how the two tunnels really meet. The import is drawn in the model's metal material (`material: metal`).

The `airlock` part in `duct.yaml` is the brick lining that closes the gap between the track's opening and the tunnel's side opening (an 830 x 930 sleeve, 150 mm walls, 152.8 mm long: from the track's wall to where the tunnel's outer arch meets the top of the hole). An import is drawn only: no face selection, no dimension
rows for it yet. It is in the Fusion export (below).

## The scan

The Poly scan of the duct lives in its own tool, **Scan Studio** (`python -m scan_studio`, port 5004; see `scan_studio/README.md`):
view and place the scan, mark P1 and P2, measure the cross-section there, and extract a clean duct model that can be added here later.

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

4. The imported metal duct is built as separate components: `metal_tunnel shell` (throat and grille slot), `grille`, `corner plates`, `access cover` and `taps` (a 10 mm radius circle at P1 and at P2). The outline in `tunnel.yaml` is the outside of the metal; the inside is one wall smaller. Its sizes are plain numbers, not user parameters.

Use a design that can hold several components (not a single-part design), and restart Duct Studio after an update before downloading the script.

The tests use a mock of the Fusion API. The script was also run in real Fusion on 2026-12-08 (through its MCP server): all parts and the metal duct built, 177 timeline items with none in error or warning.

### Building it with Claude

Fusion has an MCP server on `http://127.0.0.1:27182/mcp` (it listens only on this computer). To give Claude Code the tools:

    claude mcp add --transport http fusion http://127.0.0.1:27182/mcp

Then, in Claude Code opened in this repository, with Fusion running, ask:

> Generate the Fusion script with `python -m duct_studio.fusion_export`, run it in a new design through the Fusion MCP server, and show me a screenshot.

The model comes from `model/duct.yaml` and `scan_studio/model/tunnel.yaml`: change those (or ask Claude to) and build again, rather than editing the solids in Fusion. A build takes more than 30 seconds.

**Flue and chimney.** `duct.yaml` continues past the metal duct with `brick_flue` (9100 mm, +y) and a vertical, tapered `brick_chimney`. Tapered tubes take no openings, so the flue's arrival in the chimney wall is not cut.
