"""The clean metal tunnel: read `model/tunnel.yaml` (the owner's numbers) and build its surface as plain lists.

Plan: `project/duct-studio-scan-model-plan.md`. Everything is millimetres in the TUNNEL frame: origin on the centre line
at the middle of the start face, `y` along the tunnel (`u` in the yaml = y), `x` across, `z` up. The yaml's
`start_scan_y` and `axis_scan_xz` say where that frame sits in the scan's model frame (so the model can be laid over
the scan, or attached to the tunnel opening in Duct Studio with one transform).

The surface is the OUTER shell of the metal (the wall thickness is data, not drawn): rings of `RING_POINTS` points
along the tunnel, joined by quads. A ring blends between its neighbouring sections (square to circle, circle to
circle), so the transition is smooth by construction. Openings (the grille slot, the access opening) are left out of
the quad grid: stations are placed on their edges in length, and across the wall they snap to the nearest ring point
(`realised` in the output says what was cut). Corner strips (two groups) and the flow grille in the slot are small boxes inside the tunnel.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import trimesh
import yaml

from .scan import ScanError

DEFAULT_SPEC = Path(__file__).resolve().parent / "model" / "tunnel.yaml"
RING_POINTS = 192             # a multiple of 8, so the four corners of the square are ring points
CIRCLE_STEP_MM = 15.0         # rings this far apart through a circular opening
BLEND_STEP_MM = 25.0          # stations at most this far apart where the outline changes
SHAPES = ("square", "circle")
# wall name -> its angle band (degrees, from +x towards +z)
WALL_BANDS = {"+x": (-45.0, 45.0), "top": (45.0, 135.0), "-x": (135.0, 225.0), "bottom": (225.0, 315.0)}
WALL_ALONG = {"top": 0, "bottom": 0, "+x": 2, "-x": 2}    # which coordinate runs along the wall: x for top / bottom, z for the sides


def _number(value, where: str, positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not np.isfinite(value):
        raise ScanError(f"{where}: expected a number, got {value!r}")
    if positive and value <= 0:
        raise ScanError(f"{where}: must be above zero, got {value}")
    return float(value)


def _pair(value, where: str) -> list:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ScanError(f"{where}: expected two numbers [x, z]")
    return [_number(v, where) for v in value]


def _walls(value, where: str) -> list:
    if not isinstance(value, list) or not value or any(w not in WALL_BANDS for w in value):
        raise ScanError(f"{where}: expected a list of walls from {sorted(WALL_BANDS)}")
    return list(value)


def check_spec(raw) -> dict:
    """Check the yaml content and return it cleaned (numbers as floats). Raises ScanError with the key at fault."""
    if not isinstance(raw, dict):
        raise ScanError("tunnel.yaml: expected key: value pairs")
    spec = {"start_scan_y": _number(raw.get("start_scan_y"), "start_scan_y"),
            "axis_scan_xz": _pair(raw.get("axis_scan_xz"), "axis_scan_xz"),
            "length": _number(raw.get("length"), "length", True), "wall": _number(raw.get("wall"), "wall", True),
            "size": _number(raw.get("size"), "size", True)}
    if spec["wall"] * 2 >= spec["size"]:
        raise ScanError(f"wall: {spec['wall']} leaves no opening in a {spec['size']} mm tunnel")
    sections = raw.get("sections")
    if not isinstance(sections, list) or len(sections) < 2:
        raise ScanError("sections: need at least two (the start and the end)")
    spec["sections"] = []
    for i, item in enumerate(sections):
        where = f"sections[{i}]"
        if not isinstance(item, dict) or item.get("shape") not in SHAPES:
            raise ScanError(f"{where}: needs shape: square or circle")
        section = {"u": _number(item.get("u"), f"{where}.u"), "shape": item["shape"], "diameter": None, "centre": [0.0, 0.0]}
        if item["shape"] == "circle":
            section["diameter"] = _number(item.get("diameter"), f"{where}.diameter", True)
            section["centre"] = _pair(item.get("centre", [0, 0]), f"{where}.centre")
            reach = section["diameter"] / 2 + max(abs(section["centre"][0]), abs(section["centre"][1]))
            if reach > spec["size"] / 2 + 1e-9:
                raise ScanError(f"{where}: the circle (diameter {section['diameter']}, centre {section['centre']}) does not fit "
                                f"inside the {spec['size']} mm square")
        spec["sections"].append(section)
    us = [s["u"] for s in spec["sections"]]
    if us[0] != 0 or us[-1] != spec["length"] or any(b <= a for a, b in zip(us, us[1:])):
        raise ScanError(f"sections: u must rise from 0 to the length {spec['length']:g}, got {us}")
    for name in ("slot", "strips", "rear_strips", "access", "grille"):
        spec[name] = raw.get(name)
    if spec["slot"] is not None:
        slot = spec["slot"]
        spec["slot"] = {"u_from": _number(slot.get("u_from"), "slot.u_from"), "length": _number(slot.get("length"), "slot.length", True),
                        "walls": _walls(slot.get("walls"), "slot.walls")}
    if spec["access"] is not None:
        access = spec["access"]
        shape = access.get("shape", "rect")
        if shape not in ("rect", "circle") or access.get("wall") not in WALL_BANDS:
            raise ScanError(f"access: needs wall from {sorted(WALL_BANDS)} and shape rect or circle")
        inside = spec["size"] - 2 * spec["wall"]
        spec["access"] = {"wall": access["wall"], "shape": shape, "u_centre": _number(access.get("u_centre"), "access.u_centre"),
                          "across_centre": _number(access.get("across_centre", 0), "access.across_centre"),
                          "closed": access.get("closed", False)}
        if not isinstance(spec["access"]["closed"], bool):
            raise ScanError("access.closed: expected true or false")
        if spec["access"]["closed"] and access["wall"] != "top":
            raise ScanError("access.closed: the cover is only built on the top wall")
        if shape == "circle":
            spec["access"]["diameter"] = _number(access.get("diameter"), "access.diameter", True)
            if abs(spec["access"]["across_centre"]) + spec["access"]["diameter"] / 2 >= inside / 2:
                raise ScanError("access: the circle does not fit inside the wall")
        else:
            spec["access"].update(along=_number(access.get("along"), "access.along", True), across=_number(access.get("across"), "access.across", True))
            if spec["access"]["across"] >= inside:
                raise ScanError("access.across: wider than the wall")
    if spec["strips"] is not None:
        strips = spec["strips"]
        spec["strips"] = {key: _number(strips.get(key), f"strips.{key}", True) for key in ("first_u", "length", "width", "gap")}
        spec["strips"]["count"] = int(_number(strips.get("count"), "strips.count", True))
        first = spec["strips"]["first_u"]
        last = first + spec["strips"]["count"] * spec["strips"]["length"] + (spec["strips"]["count"] - 1) * spec["strips"]["gap"]
        _check_plates("strips", spec, spec["strips"]["width"], spec["strips"]["length"], [(first, last)])
    if spec["rear_strips"] is not None:
        rear = spec["rear_strips"]
        offsets = rear.get("offsets")
        if not isinstance(offsets, list) or not offsets:
            raise ScanError("rear_strips.offsets: expected a list of distances from `from_u` to the start of each plate")
        spec["rear_strips"] = {"from_u": _number(rear.get("from_u"), "rear_strips.from_u"), "length": _number(rear.get("length"), "rear_strips.length", True),
                               "width": _number(rear.get("width"), "rear_strips.width", True),
                               "offsets": [_number(v, f"rear_strips.offsets[{i}]") for i, v in enumerate(offsets)]}
        rear = spec["rear_strips"]
        starts = [rear["from_u"] + v for v in rear["offsets"]]
        _check_plates("rear_strips", spec, rear["width"], rear["length"], [(a, a + rear["length"]) for a in starts])
    if spec["grille"] is not None:
        spec["grille"] = _check_grille(spec)
    for name in ("slot", "access"):
        feature = spec[name]
        if feature:
            start, end = _u_range(name, feature)
            if not _in_straight_square(spec, start, end):
                raise ScanError(f"{name}: from {start:g} to {end:g} mm must lie in a straight square part of the tunnel {square_spans(spec)}")
    if spec["slot"] and spec["access"]:
        (a0, a1), (b0, b1) = _u_range("slot", spec["slot"]), _u_range("access", spec["access"])
        if a0 < b1 and b0 < a1:
            raise ScanError("slot and access overlap along the tunnel")
    return spec


def _check_plates(name: str, spec: dict, width: float, length: float, spans: list) -> None:
    """A corner plate is the hypotenuse of a 45 degree triangle (both legs `width / sqrt(2)`); every span must be in a straight square part."""
    legs = width / np.sqrt(2)
    if legs >= spec["size"] / 2 - spec["wall"]:
        raise ScanError(f"{name}.width: a plate {width:g} wide needs {legs:.0f} mm of wall on each side, more than half the inside of the tunnel")
    for start, end in spans:
        if not _in_straight_square(spec, start, end):
            raise ScanError(f"{name}: from {start:g} to {end:g} mm they must lie in a straight square part of the tunnel {square_spans(spec)}")


def _check_grille(spec: dict) -> dict:
    """The flow grille that is pushed into the slot: a frame `height` tall holding `cells` x `cells` open squares of `cell`
    separated by `divider` thick walls. Its length along the tunnel is the slot's (it fills the slot)."""
    raw = spec["grille"]
    if not spec["slot"]:
        raise ScanError("grille: needs a slot (the grille is pushed into it)")
    grille = {"cells": int(_number(raw.get("cells"), "grille.cells", True)), "cell": _number(raw.get("cell"), "grille.cell", True),
              "divider": _number(raw.get("divider"), "grille.divider", True), "height": _number(raw.get("height"), "grille.height", True)}
    grille["grid"] = grille["cells"] * grille["cell"] + (grille["cells"] - 1) * grille["divider"]      # width and height of the grid
    inside = spec["size"] - 2 * spec["wall"]
    if grille["grid"] > inside:
        raise ScanError(f"grille: the grid is {grille['grid']:g} mm across, more than the {inside:g} mm inside of the tunnel")
    if grille["grid"] > grille["height"]:
        raise ScanError(f"grille.height: {grille['height']:g} is less than the grid ({grille['grid']:g})")
    return grille


def square_spans(spec: dict) -> list:
    """(u_from, u_to) of every straight square part: where two neighbouring sections are both squares."""
    spans = []
    for a, b in zip(spec["sections"], spec["sections"][1:]):
        if a["shape"] == b["shape"] == "square":
            if spans and spans[-1][1] == a["u"]:
                spans[-1] = (spans[-1][0], b["u"])
            else:
                spans.append((a["u"], b["u"]))
    return spans


def _in_straight_square(spec: dict, start: float, end: float) -> bool:
    return any(low - 1e-9 <= start and end <= high + 1e-9 for low, high in square_spans(spec))


def _u_range(name: str, feature: dict) -> tuple:
    if name == "slot":
        return feature["u_from"], feature["u_from"] + feature["length"]
    half = feature["diameter"] / 2 if feature.get("shape") == "circle" else feature["along"] / 2
    return feature["u_centre"] - half, feature["u_centre"] + half


def load_spec(path: Path | str = DEFAULT_SPEC) -> dict:
    path = Path(path)
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ScanError(f"cannot read {path.name}: {exc}") from exc
    return check_spec(raw)


# ---------------------------------------------------------------- outlines

def _angles() -> np.ndarray:
    return np.arange(RING_POINTS) * (2 * np.pi / RING_POINTS)


def section_points(section: dict, size: float) -> np.ndarray:
    """(RING_POINTS, 2) outline points (x, z) of a section, one per ring angle."""
    theta = _angles()
    if section["shape"] == "square":
        radius = (size / 2) / np.maximum(np.abs(np.cos(theta)), np.abs(np.sin(theta)))
        return np.column_stack([radius * np.cos(theta), radius * np.sin(theta)])
    radius = section["diameter"] / 2
    return np.array(section["centre"]) + radius * np.column_stack([np.cos(theta), np.sin(theta)])


def _differs(a: dict, b: dict) -> bool:
    return (a["shape"], a["diameter"], a["centre"]) != (b["shape"], b["diameter"], b["centre"])


def station_positions(spec: dict) -> list:
    """Where rings are placed: every section, the edges of the openings, and a ring every BLEND_STEP_MM where the outline changes."""
    marks = {s["u"] for s in spec["sections"]}
    for name in ("slot", "access"):
        if spec[name]:
            marks.update(_u_range(name, spec[name]))
    if spec["access"] and spec["access"]["shape"] == "circle":       # rings through the circle, so its edge is smooth
        low, high = _u_range("access", spec["access"])
        count = int(np.ceil((high - low) / CIRCLE_STEP_MM))
        marks.update(low + (high - low) * i / count for i in range(1, count))
    for a, b in zip(spec["sections"], spec["sections"][1:]):
        if _differs(a, b):
            count = int(np.ceil((b["u"] - a["u"]) / BLEND_STEP_MM))
            marks.update(a["u"] + (b["u"] - a["u"]) * i / count for i in range(1, count))
    return sorted(round(m, 6) for m in marks)


def ring_at(spec: dict, u: float) -> np.ndarray:
    """(RING_POINTS, 2) outline at position u: the two neighbouring sections blended point by point."""
    sections = spec["sections"]
    for a, b in zip(sections, sections[1:]):
        if a["u"] <= u <= b["u"]:
            t = (u - a["u"]) / (b["u"] - a["u"])
            return (1 - t) * section_points(a, spec["size"]) + t * section_points(b, spec["size"])
    raise ScanError(f"u = {u} is outside the tunnel")


def wall_of(x: float, z: float) -> str:
    """Which wall of the square a point (relative to the centre line) belongs to."""
    angle = np.degrees(np.arctan2(z, x)) % 360.0
    for name, (low, high) in WALL_BANDS.items():
        if low <= angle < high or low <= angle - 360.0 < high:
            return name
    raise ScanError("no wall for this angle")


# ---------------------------------------------------------------- the mesh

def _box(x0, x1, y0, y1, z0, z1):
    corners = np.array([[x, y, z] for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)], dtype=float)
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    faces = [(q[0], q[1], q[2]) for q in quads] + [(q[0], q[2], q[3]) for q in quads]
    return corners, faces


def _plate(a, b, thickness_vector, u0, u1):
    """A thin plate (corners, triangle faces): from the line a-b on the wall, `thickness_vector` thick, from u0 to u1 along the tunnel.
    a and b are (x, z); the corners are numbered like `_box`."""
    corners = np.array([[a[0] + i * (b[0] - a[0]) + k * thickness_vector[0], u1 if j else u0, a[1] + i * (b[1] - a[1]) + k * thickness_vector[1]]
                        for i in (0, 1) for j in (0, 1) for k in (0, 1)], dtype=float)
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    return corners, [(q[0], q[1], q[2]) for q in quads] + [(q[0], q[2], q[3]) for q in quads]


def _corner_plates(spec: dict, width: float, u0: float, u1: float) -> list:
    """The four plates (one per inside corner) between u0 and u1: [(corners, faces)]."""
    inner, leg = spec["size"] / 2 - spec["wall"], width / np.sqrt(2)
    plates = []
    for sx in (1, -1):
        for sz in (1, -1):
            on_side_wall, on_top_wall = (sx * inner, sz * (inner - leg)), (sx * (inner - leg), sz * inner)
            inward = np.array([-sx, -sz]) / np.sqrt(2) * spec["wall"]       # the plate is one wall thick, on the tunnel side
            plates.append(_plate(on_side_wall, on_top_wall, inward, u0, u1))
    return plates


def strip_boxes(spec: dict) -> list:
    """One flat plate across every inside corner, at 45 degrees: it is the long side of a triangle whose other two sides are
    the walls (each `width / sqrt(2)` long), and it runs `length` along the tunnel. Two groups: `strips` (evenly spaced, near
    the start) and `rear_strips` (at given distances after a reference point, on the far side of the throat). Returns [(corners, faces)]."""
    plates = []
    strips, rear = spec["strips"], spec["rear_strips"]
    if strips:
        for index in range(strips["count"]):
            u0 = strips["first_u"] + index * (strips["length"] + strips["gap"])
            plates += _corner_plates(spec, strips["width"], u0, u0 + strips["length"])
    if rear:
        for offset in rear["offsets"]:
            u0 = rear["from_u"] + offset
            plates += _corner_plates(spec, rear["width"], u0, u0 + rear["length"])
    return plates


def grille_boxes(spec: dict) -> list:
    """The flow grille standing in the slot: [(corners, faces)] boxes, all `slot.length` long along the tunnel.
    Across (x) and up (z) it is centred on the tunnel's centre line: `height` tall in all, a plain bar of what is left over
    above and below the grid, and in between the grid: `cells` open squares with `divider` thick walls in both directions."""
    grille = spec["grille"]
    if not grille:
        return []
    u0, u1 = spec["slot"]["u_from"], spec["slot"]["u_from"] + spec["slot"]["length"]
    half_grid, half_height = grille["grid"] / 2, grille["height"] / 2
    boxes = []
    for z0, z1 in ((half_grid, half_height), (-half_height, -half_grid)):         # the bars above and below the grid
        if z1 > z0:
            boxes.append(_box(-half_grid, half_grid, u0, u1, z0, z1))
    pitch = grille["cell"] + grille["divider"]
    for k in range(grille["cells"] - 1):                                               # the dividers between the cells
        edge = -half_grid + grille["cell"] + k * pitch
        boxes.append(_box(edge, edge + grille["divider"], u0, u1, -half_grid, half_grid))        # up and down (a wall across x)
        boxes.append(_box(-half_grid, half_grid, u0, u1, edge, edge + grille["divider"]))        # side to side (a wall across z)
    return boxes


def _cut_by(spec: dict, u_mid: float, centroid_x: float, centroid_z: float) -> str | None:
    """'slot' or 'access' when a quad with this centre is part of that opening, else None."""
    slot, access = spec["slot"], spec["access"]
    if slot and slot["u_from"] <= u_mid <= slot["u_from"] + slot["length"] and wall_of(centroid_x, centroid_z) in slot["walls"]:
        return "slot"
    if access and not access["closed"] and wall_of(centroid_x, centroid_z) == access["wall"]:
        along = (centroid_x, 0, centroid_z)[WALL_ALONG[access["wall"]]] - access["across_centre"]
        if access["shape"] == "circle":
            if np.hypot(along, u_mid - access["u_centre"]) <= access["diameter"] / 2:
                return "access"
        else:
            start, end = _u_range("access", access)
            if start <= u_mid <= end and abs(along) <= access["across"] / 2:
                return "access"
    return None


COVER_MARGIN_MM = 40.0        # the cover reaches this far past the edge of the hole it closes
COVER_SEGMENTS = 96


def cover_boxes(spec: dict) -> list:
    """The service hatch cover when `access.closed` is set: a flat lid one wall thick lying on the OUTSIDE of the top wall over
    the access hole, `COVER_MARGIN_MM` bigger than the hole all round. [(corners, faces)], empty when the hole is open."""
    access = spec["access"]
    if not access or not access["closed"]:
        return []
    z0, z1 = spec["size"] / 2, spec["size"] / 2 + spec["wall"]
    cx, cu = access["across_centre"], access["u_centre"]
    if access["shape"] == "rect":
        half_x, half_u = access["across"] / 2 + COVER_MARGIN_MM, access["along"] / 2 + COVER_MARGIN_MM
        return [_box(cx - half_x, cx + half_x, cu - half_u, cu + half_u, z0, z1)]
    radius = access["diameter"] / 2 + COVER_MARGIN_MM
    angles = np.linspace(0, 2 * np.pi, COVER_SEGMENTS, endpoint=False)
    rim = np.column_stack([cx + radius * np.cos(angles), cu + radius * np.sin(angles)])
    corners = np.vstack([[[cx, cu, z0]], [[cx, cu, z1]], np.column_stack([rim, np.full(COVER_SEGMENTS, z0)]), np.column_stack([rim, np.full(COVER_SEGMENTS, z1)])])
    corners = corners[:, [0, 1, 2]]
    faces = []
    for k in range(COVER_SEGMENTS):
        a, b = 2 + k, 2 + (k + 1) % COVER_SEGMENTS                       # two neighbouring rim points on the bottom face
        c, d = 2 + COVER_SEGMENTS + k, 2 + COVER_SEGMENTS + (k + 1) % COVER_SEGMENTS      # and on the top face
        faces += [(1, c, d), (0, b, a), (a, b, d), (a, d, c)]            # top fan, bottom fan, the rim
    return [(corners, faces)]


def _flat_lists(boxes: list) -> dict:
    """[(corners, faces)] as one {positions, indices} pair of flat lists (empty lists when there are no boxes)."""
    positions, indices, offset = [], [], 0
    for corners, faces in boxes:
        positions.append(corners)
        indices += [offset + v for face in faces for v in face]
        offset += len(corners)
    return {"positions": np.vstack(positions).round(1).ravel().tolist() if positions else [], "indices": indices}


def tap_markers(spec: dict, taps: dict | None) -> list:
    """The P1 / P2 markers (scan frame, from taps.yaml) in the tunnel frame: [{name, point_mm, u_mm, ring}], where `ring` is the
    tunnel's outline at the marker's position (flat x, y, z list), so a viewer can show the cross-section the tap is in.
    Markers that are not on the tunnel (before its start or after its end) are left out."""
    markers = []
    for name, scan_point in (taps or {}).items():
        if scan_point is None:
            continue
        x, y, z = (scan_point[0] - spec["axis_scan_xz"][0], scan_point[1] - spec["start_scan_y"], scan_point[2] - spec["axis_scan_xz"][1])
        if not 0 <= y <= spec["length"]:
            continue
        ring = ring_at(spec, y)
        flat = np.column_stack([ring[:, 0], np.full(len(ring), y), ring[:, 1]]).round(1).ravel().tolist()
        markers.append({"name": name, "point_mm": [round(x, 1), round(y, 1), round(z, 1)], "u_mm": round(y, 1), "ring": flat})
    return markers


def build_tunnel(spec: dict, taps: dict | None = None) -> dict:
    """The model dict (JSON-ready): outer shell with the openings left out, the strips, the attach points."""
    us = station_positions(spec)
    rings = np.array([ring_at(spec, u) for u in us])                       # (stations, RING_POINTS, 2)
    count = RING_POINTS
    positions = np.zeros((len(us) * count, 3))
    positions[:, 0] = rings[:, :, 0].ravel()
    positions[:, 1] = np.repeat(us, count)
    positions[:, 2] = rings[:, :, 1].ravel()
    indices, access_quads = [], []
    for i in range(len(us) - 1):
        u_mid = (us[i] + us[i + 1]) / 2
        for k in range(count):
            a, b = i * count + k, i * count + (k + 1) % count
            c, d = (i + 1) * count + k, (i + 1) * count + (k + 1) % count
            quad = positions[[a, b, c, d]]
            opening = _cut_by(spec, u_mid, quad[:, 0].mean(), quad[:, 2].mean())
            if opening:
                if opening == "access":
                    access_quads.append(quad)
                continue
            indices += [a, c, b, b, c, d]       # counter-clockwise seen from outside: the normals point away from the centre line
    strips = _flat_lists(strip_boxes(spec))
    grille = _flat_lists(grille_boxes(spec))
    cover = _flat_lists(cover_boxes(spec))
    size = spec["size"]
    realised = {}
    for name in ("slot", "access"):
        if spec[name]:
            start, end = _u_range(name, spec[name])
            realised[name] = {"u_from": start, "u_to": end}
    if spec["access"] and spec["access"]["closed"]:
        realised["access"]["closed"] = True
    if access_quads:       # how big the cut really is after snapping to the rings and ring points
        along = WALL_ALONG[spec["access"]["wall"]]
        across = np.concatenate([q[:, along] for q in access_quads])
        length = np.concatenate([q[:, 1] for q in access_quads])
        realised["access"].update(across_mm=round(float(across.max() - across.min()), 1), along_mm=round(float(length.max() - length.min()), 1))
    return {"frame": {"origin_in_scan_mm": [spec["axis_scan_xz"][0], spec["start_scan_y"], spec["axis_scan_xz"][1]],
                      "note": "x across, y along the tunnel from the start face, z up; the origin is on the centre line at the start face"},
            "size_mm": size, "wall_mm": spec["wall"], "length_mm": spec["length"], "ring_points": count,
            "stations_mm": us, "positions": positions.round(1).ravel().tolist(), "indices": indices,
            "strips": strips, "grille": grille, "cover": cover,
            "sections": spec["sections"], "slot": spec["slot"], "access": spec["access"], "strip_spec": spec["strips"],
            "rear_strip_spec": spec["rear_strips"], "grille_spec": spec["grille"],
            "realised": realised, "taps": tap_markers(spec, taps),
            "attach": {"start": {"point_mm": [0.0, 0.0, 0.0], "normal": [0.0, -1.0, 0.0], "size_mm": size},
                       "end": {"point_mm": [0.0, spec["length"], 0.0], "normal": [0.0, 1.0, 0.0], "size_mm": size}}}


def tunnel_mesh(model: dict) -> trimesh.Trimesh:
    """The shell, the corner plates and the grille as one trimesh (tunnel frame, mm), for tests and exports."""
    meshes = [trimesh.Trimesh(np.array(model["positions"]).reshape(-1, 3), np.array(model["indices"]).reshape(-1, 3), process=False)]
    for key in ("strips", "grille", "cover"):
        part = model[key]
        if part["indices"]:
            meshes.append(trimesh.Trimesh(np.array(part["positions"]).reshape(-1, 3), np.array(part["indices"]).reshape(-1, 3), process=False))
    return meshes[0] if len(meshes) == 1 else trimesh.util.concatenate(meshes)
