# Duct Studio plan 5: the track joins the tunnel's side face

Owner, chat #18, #20, #21 (2026-12-08): the 830 x 930 hole opens into the tunnel on its side face
(`tunnel/outer_+x`), floor at the same level as before. Confirmed layout: the brick track stands beside the
tunnel on the +x side, turned a quarter turn, the hole in the track wall that faces the tunnel, its near edge
180 mm from the tunnel's start face (along y), the track extending away to +x.

## Numbers (millimetres, origin at the floor, centre of the tunnel start face)

- Tunnel: unchanged, inside 900 wide, wall 150 (assumed), so its +x outside face is at x = 600.
- Track: wall 150 (assumed), outer -x face flush against the tunnel at x = 600, inside starts at x = 750.
  Inside size is now 830 across x and 1475 along y (turned quarter turn from the old 1475 x 830).
- Hole: 830 wide along y, near edge at y = 180, so it spans y 180 to 1010 (centre 595). The track is centred on
  the hole, so its inside spans y -142.5 to 1332.5. ASSUMED: the owner has not said where the track ends.
- Heights: bottom on the floor, 950 high on the track-inside face, 930 high on the tunnel side (kept from before).

## Stages

| # | Stage | Delivers |
|---|-------|----------|
| J1 | Move the track and floor | `duct.yaml`: track and floor slab beside the tunnel, opening on the `-x` wall, centreline; a check script/test that the hole faces the tunnel and sits at y 180 to 1010 |
| J2 | Openings in an arch_tube | `spec.py`/`geometry.py`: an opening in a straight side wall of an `arch_tube` (heights up to the arch springing), faces, dimensions, Fusion export, tests |
| J3 | Cut the tunnel wall | the same hole through the tunnel's +x wall in `duct.yaml` so it is open into the tunnel, docs, README, TODO, log |

Status: J1, J2, J3 done (2026-12-08).

## Open points

- Whether the hole is wider/taller than the tunnel's straight side (inside 530 straight, then the arch): 930 high
  is more than the 530 straight part, so J2 has to cut into the arch curve or limit the hole; to settle with the
  owner after J1 is on screen.
- 830 or 840 wide, the track's extent along y, and the wall thicknesses are assumptions until the owner says.

## Hardware impact

None; all software, tested on the dev machine.
