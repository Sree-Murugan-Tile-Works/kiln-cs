"""The imported metal tunnel as build steps for the Fusion 360 script.

Everything is in the component's LOCAL frame, millimetres: X across, Y up, Z along the tunnel, with the origin on the
centre line at the start face. That is the tunnel frame of `scan_studio.tunnel` as (-x, z, u): X is mirrored so that the
frame is a proper rotation, which Fusion needs. Cross-sections are sketched on planes parallel to XY and extruded or
lofted along Z.

As in the viewer, the outline in `tunnel.yaml` is the OUTSIDE of the metal; the inside is one wall thickness smaller.
Numbers are drawn as they are (not linked to Fusion user parameters).
"""
from __future__ import annotations

import numpy as np

from scan_studio.tunnel import COVER_MARGIN_MM, _differs, grille_boxes, strip_boxes, tap_markers

CUT_MARGIN_MM = 1.0           # cuts reach this far past the metal, so no skin is left behind


def _r(value) -> float:
    return round(float(value), 4) + 0.0      # + 0.0 turns -0.0 into 0.0


def _rect(x0, x1, y0, y1) -> list:
    return [[_r(x0), _r(y0)], [_r(x1), _r(y0)], [_r(x1), _r(y1)], [_r(x0), _r(y1)]]


def _outline(section: dict, size: float, shrink: float) -> dict:
    """One cross-section, `shrink` mm inside the outer outline on every side."""
    if section["shape"] == "square":
        half = size / 2 - shrink
        return {"type": "polygon", "points": _rect(-half, half, -half, half)}
    x, z = section["centre"]
    return {"type": "circle", "centre": [_r(-x), _r(z)], "radius": _r(section["diameter"] / 2 - shrink)}


def _segments(tunnel: dict) -> list:
    """The shell between neighbouring sections: outer and inner outline at both ends; `loft` where the outline changes."""
    size, wall = tunnel["size"], tunnel["wall"]
    out = []
    for a, b in zip(tunnel["sections"], tunnel["sections"][1:]):
        out.append({"u0": _r(a["u"]), "u1": _r(b["u"]), "loft": _differs(a, b),
                    "outer": [_outline(a, size, 0), _outline(b, size, 0)],
                    "inner": [_outline(a, size, wall), _outline(b, size, wall)]})
    return out


def _prism(corners: np.ndarray) -> dict:
    """A box or corner plate from `scan_studio.tunnel` (8 corners in the tunnel frame) as an outline extruded along Z."""
    start = corners[np.isclose(corners[:, 1], corners[:, 1].min())]
    points = np.column_stack([-start[:, 0], start[:, 2]])
    centre = points.mean(axis=0)
    order = np.argsort(np.arctan2(points[:, 1] - centre[1], points[:, 0] - centre[0]))     # walk round the outline
    return {"u0": _r(corners[:, 1].min()), "u1": _r(corners[:, 1].max()), "points": [[_r(x), _r(y)] for x, y in points[order]]}


def _slot_cuts(tunnel: dict) -> list:
    """The grille slot as prisms along Z, one per wall named, across the full inside of that wall."""
    slot = tunnel["slot"]
    if not slot:
        return []
    inside = tunnel["size"] / 2 - tunnel["wall"]
    near, far = inside - CUT_MARGIN_MM, tunnel["size"] / 2 + CUT_MARGIN_MM
    rects = {"top": _rect(-inside, inside, near, far), "bottom": _rect(-inside, inside, -far, -near),
             "+x": _rect(-far, -near, -inside, inside), "-x": _rect(near, far, -inside, inside)}      # local X = -x
    return [{"u0": _r(slot["u_from"]), "u1": _r(slot["u_from"] + slot["length"]), "points": rects[wall]} for wall in slot["walls"]]


def _round_or_rect(access: dict, grow: float) -> dict:
    """The access outline seen from above, `grow` mm bigger all round, as a shape on a horizontal (XZ) plane."""
    x, u = -access["across_centre"], access["u_centre"]
    if access["shape"] == "circle":
        return {"type": "circle", "centre": [_r(x), _r(u)], "radius": _r(access["diameter"] / 2 + grow)}
    half_x, half_u = access["across"] / 2 + grow, access["along"] / 2 + grow
    return {"type": "polygon", "points": _rect(x - half_x, x + half_x, u - half_u, u + half_u)}


def _access(tunnel: dict) -> tuple[dict | None, dict | None]:
    """(hole, cover): an open access hole is cut through the wall; a closed one is a lid lying on the top wall."""
    access = tunnel["access"]
    if not access:
        return None, None
    size, wall = tunnel["size"], tunnel["wall"]
    if access["closed"]:
        return None, {"y": _r(size / 2 + wall / 2), "thickness": _r(wall), "shape": _round_or_rect(access, COVER_MARGIN_MM)}
    if access["wall"] != "top":
        raise ValueError(f"Fusion export: an open access hole is only supported in the top wall, not {access['wall']}")
    return {"y": _r(size / 2 - wall / 2), "thickness": _r(wall + 2 * CUT_MARGIN_MM), "shape": _round_or_rect(access, 0)}, None


def metal_data(ident: str, material: str, tunnel: dict, frame: dict, taps: dict | None = None) -> dict:
    """The whole import: `tunnel` is the checked spec from `scan_studio.tunnel`, `frame` places the local frame in the world."""
    hole, cover = _access(tunnel)
    return {"id": ident, "material": material, "frame": frame,
            "segments": _segments(tunnel),
            "slot_cuts": _slot_cuts(tunnel),
            "hole": hole, "cover": cover,
            "grille": [_prism(corners) for corners, _ in grille_boxes(tunnel)],
            "plates": [_prism(corners) for corners, _ in strip_boxes(tunnel)],
            "taps": [{"name": str(m["name"]).upper(), "u": _r(m["point_mm"][1]),
                      "point": [_r(-m["point_mm"][0]), _r(m["point_mm"][2])]} for m in tap_markers(tunnel, taps)]}
