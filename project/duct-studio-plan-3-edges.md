# Duct Studio, plan 3: select edges as well as faces

Requested by the owner in the Duct Studio chat, 2026-12-07: "make a multi stage plan so that I can
click on edges as well, like surfaces. Build it and commit it in each stage."

## What the owner gets

- Hover near an edge and it lights up; click to select it, like a face. Edges win over faces when the
  pointer is within a few pixels of one (as in CAD programs).
- A selection filter: **Faces**, **Edges** or **Both** (default Both).
- A card for each selected edge: id, part, length in mm, kind (straight or circle, with the diameter in
  mm), the two faces it joins, and its end points in mm.
- The selected edge shows its length in mm on screen, and can be kept as a saved dimension.
- Selected edges go to Claude in the chat like faces do, so "this edge" is unambiguous.

## Design

- **Edge ids:** `part/edge:<faceA>~<faceB>` with the two face names sorted, for example
  `brick_track/edge:end_end~outer_+x`. If two separate edges join the same pair of faces (for
  example either side of an opening) the later ones get `#2`, `#3`, ordered by position.
- **Edges come from the mesh** (Python, `edges.py`): the boundary of every face is found, straight pieces are
  merged, and a boundary piece that two faces share is an edge between them. This works for every part
  kind and automatically for openings and any later feature.
- **Picking in the browser** measures the distance in pixels from the pointer to each edge on screen
  (threshold 8 px) and ignores edges hidden behind a surface or removed by a section cut.
- **Thick highlight lines** use three.js `Line2`, vendored next to the other three.js files.

## Stages

| # | Stage | Delivers |
|---|-------|----------|
| E1 | Edge model | `edges.py`: edges with ids, faces, length, kind, end points; in the model API; unit tests (counts, lengths, circles, ids unique and stable) |
| E2 | Pick and select edges | hover highlight, click, shift-click, Faces/Edges/Both filter, edge cards, edges in the chat context, tests in a real browser |
| E3 | Edge dimensions | selected edge length drawn in mm, "Note this length" saves it as a dimension, measure tool snaps to edge end points (already: they are vertices; midpoint snapping dropped, not needed) |

Status: E1, E2, E3 done (2026-12-08).

## Hardware impact

None; all software, tested on the dev machine.
