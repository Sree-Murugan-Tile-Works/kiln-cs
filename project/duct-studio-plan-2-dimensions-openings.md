# Duct Studio, plan 2: dimensions in mm, floor reference, openings

Requested by the owner in the Duct Studio chat, 2026-12-07: show dimensions **in mm only**, show the
dimensions of everything the owner expects to be noted, and add the **opening** in the brick track's
back wall (with its draft angle). One commit per stage, tests at each stage.

## Owner's words about the opening (message #6, unchanged)

> in the face i have selected there is a small opening. this said opening is going inside that place
> into another tunnel area. the opening on total is 830 x 930 (height from ground). also the opening
> opens at height of 950 and there is a draft angle there. make this opening.
> (selected face: `brick_track/inner_+y`)

## How this is read (updated after the owner's message #8; the first reading was wrong)

Owner: "930 is from the bottom (the face I call bottom, `brick_track/end_end`). I am talking about the
height of the opening: first the opening is 950 high, but as it goes in the actual opening is only 930, so
it is like a triangle. The horizontal length between both heights is 150 mm. On the other side I have the
inside dimension, I will describe it next. Make the hole for now."

- The opening is in the back wall (+y) of the brick track, **830 mm wide**, centred.
- Heights are measured **up from the floor** (the bottom face). On the face the owner selected
  (`inner_+y`) the opening is **950 mm** high; **150 mm further in** it is only **930 mm** high. The top
  edge slopes down 20 mm over 150 mm (about 7.6 degrees): the "triangle" the owner describes.
- The hole is therefore **150 mm deep**. Wall thickness is still unknown, so the wall is assumed to be
  150 mm (one hole depth) until the owner gives the other side's dimensions. Only the outside size depends on it.
- Floor reference: `floor_z` in the spec (-2442 for the owner's track).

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

Status 2026-12-07: all five stages done, one commit each.

## Hardware impact

None. All software, tested on the dev machine. The Fusion script is still only tested against a mock of
the Fusion API.
