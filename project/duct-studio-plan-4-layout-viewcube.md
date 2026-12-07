# Duct Studio, plan 4: screen layout, orbit and a view cube

Requested by the owner, 2026-12-07: "run the GUI and check how you can improve the screen ratio; some things
don't fit well on the screen; resize and make it easy to access; we could use some orbit; also have that cube
programmed that makes it easy to view around the object. Make a multi-stage plan, build it, commit each stage."

## What was wrong (checked in real Chrome at 1366x768, 1920x1080 and 1100x700)

- Two fixed side panels (230 + 320 px) take 550 px; on a 1366 px laptop the 3D view is only 3/5 of the screen
  and split again with the top/side views.
- Every section of both panels is always open, so each panel is about twice the screen height; the part list,
  the scan and sketch tools and the chat all compete for the same space.
- The cut input row and the scan controls are clipped at the panel edge (the "Cut / Pick" buttons are cut off).
- Dimension labels sit on top of each other (two "opening H" labels, "D" labels on the same spot).
- At 1100 px wide the 3D canvas drew blank in the test screenshot.
- No automatic orbit, and no quick way to look at the model from a chosen side except the toolbar buttons.

## Stages

| # | Stage | Delivers |
|---|-------|----------|
| L1 | Fit the screen | sections fold open/closed (remembered), sensible defaults (chat and selection open, rarely used tools closed), narrower panels, clipped inputs fixed, blank-canvas bug at narrow widths fixed, panels hide with one click (keys `[` and `]`) so the 3D view can take the whole width |
| L2 | Resizable layout | drag the dividers between panels and views; view layout presets (3D only / 3D + two views / 2x2); sizes remembered |
| L3 | Readable labels | dimension labels that overlap are nudged apart, label groups can be switched off (part sizes, openings, measurements), smaller labels in small views |
| L4 | Orbit | Orbit button (key `O`) turns the model slowly around the vertical axis, stops when you touch it, speed slider; damping; double-click focuses the point under the pointer |
| L5 | View cube | cube in the corner of the 3D view that follows the camera; click a face, edge or corner to look from there, drag it to orbit, a home button, arrows to turn 90 degrees; labels FRONT, BACK, LEFT, RIGHT, TOP, BOTTOM in spec axes |
| L6 | Wrap up | tests at three screen sizes, README, notes |

Each stage: tests, one commit.

## Hardware impact

None; all software, tested on the dev machine.
