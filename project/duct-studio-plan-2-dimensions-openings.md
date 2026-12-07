# Duct Studio, plan 2: dimensions in mm, floor reference, openings

Requested by the owner in the Duct Studio chat, 2026-12-07: show dimensions **in mm only**, show the
dimensions of everything the owner expects to be noted, and add the **opening** in the brick track's
back wall (with its draft angle). One commit per stage, tests at each stage.

## Owner's words about the opening (message #6, unchanged)

> in the face i have selected there is a small opening. this said opening is going inside that place
> into another tunnel area. the opening on total is 830 x 930 (height from ground). also the opening
> opens at height of 950 and there is a draft angle there. make this opening.
> (selected face: `brick_track/inner_+y`)

## How this is read (ASSUMPTION, to be confirmed by the owner)

- The opening is in the back wall (+y) of the brick track, **830 mm wide**, centred on the wall.
- On the **inside face** it runs from the **floor** up to **930 mm above the floor**.
- On the **outside face** (the far side of the 230 mm wall, towards the other tunnel) the top edge is at
  **950 mm above the floor**. That 20 mm rise over the wall thickness is the **draft** (about 2.5 degrees).
- Everything is a number in the spec, so a different reading is a one-line change.

## Rules for this work

- Every length is shown in **mm** (labels carry the unit; areas in mm2). Draft is shown as a rise in mm on
  the drawing; the angle in degrees appears only in the table, because an angle cannot be given in mm.
- The inside size is the one that is shown and focused on (earlier instruction).

## Stages

| # | Stage | Delivers |
|---|-------|----------|
| A | Millimetres only | every number in the viewer carries mm (dimension labels, areas in mm2, fly-through distance, tooltips); no metres anywhere |
| B | Floor reference and noted dimensions | `floor_z` in the spec, grid and floor drawn at the floor, heights above the floor noted for parts, wall thickness noted |
| C | Openings in the spec and geometry | `openings:` (rectangular hole through a vertical wall, optional draft), hole drawn with its own faces, dimensions and draft listed, validation |
| D | The owner's opening | the 830 mm opening with the 930 / 950 mm heights added to the model, with its dimensions noted on screen |
| E | Fusion 360 and mesh export of openings | the Fusion script cuts the opening; OBJ already follows the geometry |

## Hardware impact

None. All software, tested on the dev machine. The Fusion script is still only tested against a mock of
the Fusion API.
