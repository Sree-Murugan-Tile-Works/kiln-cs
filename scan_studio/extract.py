"""Turn the scan into a small clean duct model: dimensions along the duct and one fitted outline per station.

The model is a plain dict (saved as `scan_model.json`). It carries the numbers (length, outer and flow size and area
at every station, where P1 and P2 are) and, for each station, a `ring`: a fixed number of 3D points (model mm) that
`static/js/scan_model.js` lofts into a three.js duct. The scan mesh itself is not part of it, so the model is small
and can be added to Duct Studio later.

Each station is the cross-section at a position `s` along the duct axis. Its outline is fitted to a rectangle or a
circle when the scan is that shape (within `FIT_RATIO`), else it is the simplified scan outline. Outlines the scan
could not close (gaps) are left out and listed, so the loft bridges them.
"""
from __future__ import annotations

import numpy as np
from shapely import minimum_bounding_circle
from shapely.geometry import Polygon

from .scan import (ScanError, Scan, _plane_basis, _plane_polygons, _shrink, load_taps, resolve_axis,
                   TAP_NAMES)

DEFAULT_STEP_MM = 100.0
RING_POINTS = 64            # every station ring has this many points, so rings can be lofted into each other
POINTS_PER_SIDE = RING_POINTS // 4
FIT_RATIO = 0.97            # a shape counts as a rectangle / circle when it fills this much of the fitted one
SIMPLIFY_MM = 5.0           # tolerance when the outline is neither (the polygon fallback)
MIN_STATIONS = 2
MAX_STATIONS = 400


def _resample(ring_xy: np.ndarray, count: int) -> np.ndarray:
    """`count` points evenly spaced by length along a closed 2D outline."""
    closed = np.vstack([ring_xy, ring_xy[:1]])
    lengths = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(closed, axis=0), axis=1))]
    targets = np.linspace(0.0, lengths[-1], count, endpoint=False)
    return np.column_stack([np.interp(targets, lengths, closed[:, 0]), np.interp(targets, lengths, closed[:, 1])])


def _counter_clockwise(points: np.ndarray) -> np.ndarray:
    x, y = points[:, 0], points[:, 1]
    return points if 0.5 * np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y) > 0 else points[::-1]


def fit_outline(polygon: Polygon) -> dict:
    """Describe an outline: its kind ('rectangle', 'circle' or 'polygon'), size, and a RING_POINTS ring (2D)."""
    outer = Polygon(polygon.exterior)
    box = outer.minimum_rotated_rectangle
    centre_circle = minimum_bounding_circle(outer)
    circle_ratio = outer.area / centre_circle.area
    rect_ratio = outer.area / box.area
    if circle_ratio >= FIT_RATIO and circle_ratio > rect_ratio:
        centre = np.array(centre_circle.centroid.coords[0])
        radius = float(np.sqrt(centre_circle.area / np.pi))
        angles = np.linspace(0, 2 * np.pi, RING_POINTS, endpoint=False)
        ring = centre + radius * np.column_stack([np.cos(angles), np.sin(angles)])
        return {"kind": "circle", "diameter_mm": 2 * radius, "ring": ring, "centre": centre}
    if rect_ratio >= FIT_RATIO:
        corners = np.array(box.exterior.coords)[:4]
        corners = _counter_clockwise(corners)
        sides = []
        for i in range(4):
            a, b = corners[i], corners[(i + 1) % 4]
            sides.append(a + (b - a) * (np.arange(POINTS_PER_SIDE) / POINTS_PER_SIDE)[:, None])
        ring = np.vstack(sides)
        edge_a, edge_b = np.linalg.norm(corners[1] - corners[0]), np.linalg.norm(corners[2] - corners[1])
        return {"kind": "rectangle", "width_mm": float(max(edge_a, edge_b)), "height_mm": float(min(edge_a, edge_b)),
                "ring": ring, "centre": np.array(box.centroid.coords[0])}
    simple = outer.simplify(SIMPLIFY_MM)
    ring = _resample(_counter_clockwise(np.array(simple.exterior.coords)[:-1]), RING_POINTS)
    return {"kind": "polygon", "ring": ring, "centre": np.array(outer.centroid.coords[0])}


def _flow_area(polygon: Polygon, wall_mm: float) -> float:
    """Flow area from the scan's own outline shrunk by the wall, the same way `tap_area` does it. (Not from the
    fitted circle or rectangle: a fitted circle is a little bigger than the scan outline, so its flow area could
    come out larger than the outer area.)"""
    inner = _shrink(Polygon(polygon.exterior), wall_mm)
    if inner is None:
        raise ScanError(f"a wall of {wall_mm} mm leaves no flow area in the cross-section at one of the stations")
    return float(inner.area)


def extract_model(scan: Scan, scan_dir, axis="y", step_mm: float = DEFAULT_STEP_MM, wall_mm: float | None = None) -> dict:
    """Cut the scan every `step_mm` along the duct axis and fit each cut. Returns the model dict."""
    if not step_mm >= 1:
        raise ScanError("step_mm must be at least 1")
    wall = scan.config["wall_mm"] if wall_mm is None else float(wall_mm)
    normal = resolve_axis(scan, axis)
    u, v = _plane_basis(normal)
    along = scan.geometry.vertices @ normal
    start, end = float(along.min()), float(along.max())
    count = int((end - start) // step_mm) + 1
    if count < MIN_STATIONS:
        raise ScanError("the scan is shorter than one step along this axis")
    if count > MAX_STATIONS:
        raise ScanError(f"{count} stations is too many (at most {MAX_STATIONS}): use a larger step")
    origin_point = scan.geometry.bounds.mean(axis=0)
    base = origin_point - normal * float(origin_point @ normal)      # the axis passes through the scan's centre
    stations, skipped = [], []
    for i in range(count):
        s = start + i * step_mm
        centre_plane = base + normal * s
        polygons, to_3d, open_paths = _plane_polygons(scan.geometry, centre_plane, normal)
        if not polygons:
            skipped.append({"s_mm": round(s, 1), "reason": f"{open_paths} open lines" if open_paths else "nothing cut"})
            continue
        polygon = max(polygons, key=lambda p: Polygon(p.exterior).area)
        fitted = fit_outline(polygon)
        ring_3d = (np.column_stack([fitted["ring"], np.zeros(len(fitted["ring"])), np.ones(len(fitted["ring"]))])
                   @ to_3d.T)[:, :3]
        if float(np.sum(np.cross(ring_3d, np.roll(ring_3d, -1, axis=0)), axis=0) @ normal) < 0:
            ring_3d = ring_3d[::-1]   # every ring runs the same way round the axis, so the loft is not twisted
        outer_area = float(Polygon(polygon.exterior).area)
        flow_area = _flow_area(polygon, wall)
        station = {"s_mm": round(s, 1), "kind": fitted["kind"], "outer_area_mm2": round(outer_area, 1),
                   "flow_area_mm2": round(flow_area, 1),
                   "centre_mm": ((np.append(fitted["centre"], [0.0, 1.0]) @ to_3d.T)[:3]).round(1).tolist(),
                   "ring": ring_3d.round(1).tolist()}
        for key in ("diameter_mm", "width_mm", "height_mm"):
            if key in fitted:
                station[key] = round(fitted[key], 1)
        # one reference direction for every ring: start each at its point farthest along `u`
        projected = ring_3d @ u
        station["ring"] = np.roll(ring_3d, -int(np.argmax(projected)), axis=0).round(1).tolist()
        stations.append(station)
    if len(stations) < MIN_STATIONS:
        raise ScanError("fewer than two closed cross-sections: the scan has too many gaps to extract a model")
    taps = load_taps(scan_dir)
    return {"scan": scan.name, "axis": normal.round(5).tolist(), "wall_mm": wall, "step_mm": float(step_mm),
            "length_mm": round(end - start, 1), "start_s_mm": round(start, 1),
            "stations": stations, "skipped": skipped,
            "taps": {name: (None if taps[name] is None else
                            {"point_mm": taps[name], "s_mm": round(float(np.array(taps[name]) @ normal), 1)})
                     for name in TAP_NAMES}}
