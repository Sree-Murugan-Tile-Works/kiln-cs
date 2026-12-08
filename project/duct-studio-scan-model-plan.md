# Scan Studio: the clean metal tunnel model (plan)

Date: 2026-12-08. Status: **S1 to S4 built** (see "Result" at the end); open points below are answered where the scan could answer them.

## Goal

Replace the noisy extracted loft (`scan_studio/out/scan_model.json`) with a clean model of the metal tunnel built from
the owner's dimensions, with the scan used to check them and to fill what is not given. The result is a JS file that
builds the model in three.js and attaches to the tunnel opening in Duct Studio.

## What the owner gave (chat, 2026-12-08)

All distances are measured from the **start of the tunnel, scan y = -3746 mm** (the owner's answer). Wall 5 mm.

| Feature | Owner's words | Reading used |
|---|---|---|
| Tunnel | metal, 1060 x 1060 mm | square section, 1060 x 1060 (outside or inside: see open points) |
| Grille slot | an opening of 190 mm, to insert a grille that helps linear flow | a slot 190 mm along the tunnel, across the full width (owner confirmed) |
| Corner strips | plates at the side, 190 long and 410 in length, welded in the corner on 4 sides, first at 820 mm from start, then 260 | angle strips in each of the 4 inside corners, legs 190, 410 long; the first starts at 820 mm, the next 260 mm after the first ends (owner confirmed) |
| Access opening | another opening for people to enter for service | size and wall not given |
| Transition | smooth change of profile from square to circle | lofted from the 1060 square to the big circle |
| Big circle | 1030 mm diameter | circle, 1030 |
| Small circle | 69 dia, taken as **690 mm** (owner confirmed) | circle, 690; smooth cone from the big circle |
| Circle offset | from the bottom of both circles: 20 mm vertical and 35 mm horizontal | the two circles are not on one centre line: the small circle's bottom is 20 mm above (or below) and 35 mm to one side of the big circle's bottom, direction to confirm |

## What the cleaned scan says (`07_12_2026_clean.glb`, 61 stations, y from -3746 to 2254)

Distances below are from the start (scan y + 3746). The scan shows the OUTSIDE surface, so plates and welds make it wider.

- **Big circle:** a station at scan y = -446 (3300 from start) is a fitted circle of 1028 mm. This matches 1030.
- **Square to circle:** squares of about 1100 x 1045 at 2700 to 3200, narrowing to the circle by 3300. So the transition
  is about 600 mm long (to be measured properly in stage 1).
- **Cone to the throat:** circle 1028 (3300) to 926 (3400) to 805 (3500) to about 686 (3600) to about 627 to 649
  (3700 to 3800). The scan's outside diameter at the throat is 627 to 649 mm, **smaller than 690**: open point 1.
- **Step back:** from 3800 to 3900 the area jumps from 0.33 to 0.95 m2, an abrupt step back out to a square.
- **Corner strips (hypothesis):** the width is about 1200 against a height of about 1050 from 600 to 1800 from start.
  First strip 820 to 1230, second 1490 to 1900. The widening matches roughly; stage 1 checks the exact positions.
- **Grille slot (hypothesis):** three cuts at 200, 300 and 400 from start are broken (areas 65,000 / 65,000 / 4,000 mm2
  against about 1,130,000 around them): the scan sees through an opening there. About 190 mm plus the cut spacing.
- **Access opening (hypothesis):** the width grows to 1330 at 5000 and 5200 from start (scan y 1254 and 1454): a hatch
  frame or a bulge, about 300 long.
- Other noise: the start (scan y -3746 to -3646) and the far end are scan edges; the end station is skipped ("10 open lines").

## Stages

**S1. Analyse the scan against the numbers** (`scan_studio/analyse.py`, read-only on the scan, output in `out/`).
Find from the cleaned mesh: where the tunnel starts, the exact positions of the slot, the strips, the access opening,
the start and end of the square-to-circle transition, the cone and the throat, and the offset between the two circle
centres. Report each against the owner's number (difference in mm) so the owner can see what the scan supports.

**S2. The clean model as data** (`scan_studio/model/tunnel.yaml`, one file, the owner's numbers plus the S1 findings,
each marked `owner` or `from scan` or `ASSUMED`). `scan_studio/tunnel.py` reads it, checks it (a slot inside the
length, strips not overlapping, circles inside the square) and produces the geometry: rings along the tunnel for the
loft, the opening cut-outs and the strips. All geometry stays in Python; the page only draws it (owner's rule).

**S3. The JS file** (`scan_studio/static/js/tunnel_model.js`): `buildTunnelModel(model)` returns a three.js group (model
millimetres, Z up, as `scan_model.js` does) with the square tunnel, the transition, the cone, the openings and the
strips, plus an `attach` point at the open end so Duct Studio can place it at the tunnel opening (the transform comes
from the plan-5 junction, not from this file). Scan Studio shows it next to the scan, with a switch for the overlay and
a view of the difference to the scan.

**S4. Tests and the report.** `tests/scan_studio/test_tunnel.py` (spec rules, ring areas, opening cut-outs, strip
positions, the area at each station against the scan within a stated tolerance); the Playwright check of the page
(skipped when Chrome is missing). Update `scan_studio/README.md`, `TODO.md`, `Claude_log.md`. Hardware impact: none.

## Open points (owner)

1. **Small circle:** the scan's outside is 627 to 649 mm, below 690. Is 690 the inside diameter, or is the scan low
   there? (With a 5 mm wall the outside would be 700.) The model uses 690 until told.
2. **Is 1060 the inside or the outside size?** Used as the inside size (so the outside is 1070 with the 5 mm wall)
   until told; the scan's outside squares (1050 to 1100) are consistent with either.
3. **Access opening:** size, wall (top, side, bottom) and position from the start. Hypothesis from the scan: about 300
   long near 5000 from start.
4. **Grille slot:** top or side, and the position from the start. Hypothesis from the scan: about 200 to 400.
5. **Offset direction of the two circles:** which way is the 20 mm vertical and the 35 mm horizontal.
6. **The step back** at 3800 to 3900 from start: real or a scan gap? (There is no plate: owner, 2026-12-08.)
7. **The part after the throat** (3900 to the end): is it the same 1060 square all the way, and where does it end?

## Not in this plan

Using any area in `calc_pv` (the owner's decision, see `CLAUDE.md`); the brick tunnel and track (Duct Studio plans 5);
changing the cleaned scan file or the cleaning steps.

## Result (2026-12-08, built in one pass after the owner's go-ahead)

Files: `scan_studio/model/tunnel.yaml`, `tunnel.py`, `analyse.py`, `static/js/tunnel_model.js`, routes `GET /api/scan/tunnel.json`,
`POST /api/scan/tunnel/analyse`, `GET /api/scan/tunnel/analysis.json`, a "Clean tunnel model" panel in the page; tests
`test_tunnel.py` (34), `test_analyse.py` (12), two browser tests. Scan Studio suite: 166 passed.

What the analysis of the cleaned scan says (u from the start, scan y = -3746):

| Finding | Scan | Used in the yaml |
|---|---|---|
| Size from the area (sqrt of the median straight area) | 1061.2 mm | 1060, taken as the OUTSIDE size (open point 2 answered by the scan) |
| Big circle | reached at u 3300, 1028.1 mm | owner: 1030 at 3300 |
| Square starts to narrow | u 2860 | 2860 |
| Throat | flat from 3680 to 3780, outside 623 to 638 mm | 690 at 3660 to 3800 (**conflict**, open point 1) |
| Small circle centre minus big circle centre | x +23.0, z -14.2 | [23, -14] (owner said 35 / 20: same order, directions from the scan; open point 5) |
| Step back | area from 1.2 x throat to 0.9 x straight between 3860 and 3920 | real (open point 6), blended 3800 to 3920 |
| Slot gap | 200 to 460, centre 330 | owner's 190 mm centred at 330 (235 to 425); the scan keeps only the +x wall there, so the slot is cut in the top, bottom and -x walls (ASSUMED) |
| Axis | turned about 2.5 degrees about z against scan y | not applied (the model is straight, in its own frame) |
| Corner strips, access opening | cannot be seen (inside corners; the access position is a guess) | owner's strip numbers; access ASSUMED: top wall, 600 x 600, centred at 5500 |

Still open for the owner: points 1, 3, 4 and 7 above (small circle size, access opening, slot wall and position, the
part after the throat is taken as the same square to the end at 6000), and where Duct Studio attaches the tunnel.
The opening edges snap to ring points across a wall (192 per ring): the access opening came out 612 mm across, not 600.

## Update (2026-12-08, later): owner's answers and the attach in Duct Studio

- Owner: the top wall has BOTH the grille slot and a circular hole for a person to enter; use 690 for the small circle; attach it in Duct Studio.
- Slot: in the top wall only, across the full width (the yaml changed from top, bottom, -x). The scan's top plate has no surface across the width from u 290 to 410, centre 355 (yaml: 255 to 445, centre 350).
- Access hole: circular, in the top wall. The scan shows a smooth dome about 120 mm high over the gap (the scan fills a hole that way), centre u 2433 and 79 mm off the centre line, 557 long and 277 wide at the 5th to 95th percentile. Modelled as a circle of 450 mm, centre u 2440, 70 mm off the centre line (+x). The diameter is good to about +-100 mm: **the owner should confirm it.**
- New in `analyse.py`: the top-plate findings (the slot edges, the dome over the hole). `tunnel.py` now cuts a circular access opening (rings every 15 mm through it).
- Duct Studio: `imports:` in `duct.yaml` (`duct_studio/spec.py` `Import`, `duct_studio/imports.py`), `/shared/tunnel_model.js`, `world.js`. The metal tunnel starts on the end face of the brick tunnel (y = 12230), runs +y, inside of its floor on `floor_z`: **assumed**, with `offset` to correct it. The brick tunnel's inside is 900 x 980, the metal duct is 1060 outside, so they do not mate exactly: owner to say how they meet. Drawn only (no face selection, no dimension rows, no Fusion export).
- Tests: `tests/duct_studio/test_imports.py` (25), `test_import_gui.py` (2); Scan Studio 7 more (circular opening, top plate).

## Update (2026-12-08, evening): corner plates, metal material, brick lining

- Corner plates (owner): a flat plate 410 wide across each inside corner at 45 degrees, so with the two walls it forms a triangle whose hypotenuse is the plate (legs 410 / sqrt 2 = 290 mm each); 190 mm long along the tunnel (the length welded to the metal); first at 820 mm from the start, the next 260 mm after the first ends (820 to 1010, 1270 to 1460). `strips` in `tunnel.yaml` now takes `width` instead of `leg`; `tunnel.py` builds one plate per corner (8 corners x 4 = 64 points per place pair).
- The metal tunnel taken from the scan is made of metal: the Duct Studio import has `material: metal` (default) and is drawn with the model's metal material; Scan Studio's own overlay stays orange.
- Chat #23 to #25 (close the opening like an airlock, connect the two edges, brick lining): new brick part `airlock` in `duct.yaml`, a rect_tube sleeve 830 x 930 inside, 150 mm walls, from the track's wall (x = 600) to x = 447.2 where the outer arch meets the top of the hole. Wall 150 is assumed. The edges it joins are the two the owner selected.

## Update (2026-12-08, night): rear plates, flow grille, brick flue and chimney
- `rear_strips` in `tunnel.yaml`: the same 410 x 190 plate, starting 390 and 1630 mm after a reference at u 3850 (the end of the throat, assumed; the scan's torn patches at 4240 and about 5420 fit it).
- `grille` in `tunnel.yaml`: 5 x 5 open cells of 200, 5 mm dividers (grid 1020 exactly), as long as the slot (190), 1060 tall with a plain 20 mm bar above and below (assumed, centred).
- `duct.yaml`: `brick_flue` (1060 inside, 150 wall, 9100 long from the end of the metal duct) and `brick_chimney` (1060 to 1000 inside, 38.1 m high assumed). Open: inside or outside sizes, height (125 or 120 ft in the old notes), wall, and the opening where the flue meets the chimney.
