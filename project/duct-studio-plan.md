# Duct Studio: build plan

A local web tool where the owner and Claude build a 3D model of the exhaust duct together: the owner
sees it live, selects faces, sketches on them and chats; Claude edits the model and it reloads; at the
end the model moves to Fusion 360. Written 2026-12-07.

## Decisions

1. **The model is a YAML spec** (`duct_studio/model/duct.yaml`), not hand-written three.js. Parts are
   real primitives (round tube, rectangular tube or frustum, solid blocks, plates) with dimensions in
   mm, a material (`metal` or `brick`), wall thickness, origin and axis. Fusion 360 cannot turn a mesh
   into parametric geometry, so every part must be a primitive that the exporter can rebuild.
2. **Python builds the meshes** (`duct_studio/geometry.py`); the browser only draws them. One source of
   truth for faces, areas, planes and dimensions, testable with pytest, and the Fusion exporter reads
   the same spec.
3. **Stable face ids** `part_id/face`, for example `chimney/outer_+x`, `duct_1/inner`, `plate/end_start`.
   Rectangular parts name side faces by world axis; round parts have `outer`, `inner`; every part has
   `end_start` and `end_end`.
4. **Chat bridge by file.** The chat box posts to the server, which appends to one log,
   `duct_studio/state/chat.jsonl` (text, selected faces, sketch, camera, screenshot path). Claude
   watches it (`python -m duct_studio.chat watch`) and replies with
   `python -m duct_studio.chat reply "..."`, which lands in the chat panel. Claude then edits the spec
   and the viewer reloads itself. Option left for later: have the server call the Claude API directly.
5. **Stack:** Flask, vanilla JS, three.js 0.187 vendored under `static/vendor/three` (import map, no
   build step), YAML for the spec and sketches, pytest.
6. **Coordinates:** spec is Z up, millimetres, right-handed. The viewer converts to three.js Y up.
7. **Update 2026-12-07: the shipped model is empty** (owner will enter the data). The original starting values, kept only as a test fixture, were placeholders taken from the simulation parameters
   (`sim/params.py`): round duct 1250 mm, chimney 38.1 m tall, square 1524 mm at the base to 914 mm at
   the top, plate bore ratio 0.7. Lengths and wall thicknesses not found in the repo are guesses and
   are marked `# placeholder` in the spec for the owner to replace.

## Stages (one commit each, tests run at each)

| # | Stage | Delivers |
|---|-------|----------|
| 0 | Skeleton | spec loader and validator, mesh builder with face ids, Flask API, starter spec |
| 1 | Viewer | 3D view, orbit/pan/zoom, grid, metal and brick materials, legend, part toggles |
| 2 | Orthographic views | top and side views next to the 3D view, with dimension labels |
| 3 | See inside | clipping planes per axis, x-ray per material, in-duct fly-through |
| 4 | Selection | hover and click faces, multi-select, face info panel |
| 5 | Sketch on face | 2D sketch overlay on a planar face, saved to `sketches.yaml` |
| 6 | Chat | chat panel, inbox/outbox bridge, selection, sketch and screenshot attached |
| 7 | Live reload and history | reload on spec change (SSE), snapshot of every spec version with a change summary and restore (not git: works on uncommitted edits) |
| 8 | Dimensions | measure tool, saved annotations, key-dimension table |
| 9 | Fusion 360 export | generated Fusion Python script with named parameters; OBJ mesh as fallback (STEP needs a CAD kernel, not available) |

## Dev machine versus hardware

Everything here is software and is tested on the dev machine (pytest for Python, `node --check` for JS
syntax, headless browser screenshots for the viewer). Only stage 9 needs a real application:
Fusion 360. Claude cannot run it, so the owner runs the generated script once and reports errors.

## Status

All ten stages built and committed 2026-12-07 (one commit each, tests run at each stage). See `duct_studio/README.md`. The Fusion script is tested against a mock of the Fusion API only; the first run inside Fusion is still to be done by the owner.
