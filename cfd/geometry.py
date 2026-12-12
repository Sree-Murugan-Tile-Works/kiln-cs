"""The flow domain of the metal tunnel for CFD: its INSIDE surface as a closed triangle mesh, plus tap and area helpers.

Plan: `project/nozzle-cfd-plan.md` (step 3b). Dev-machine only. The tunnel model (`scan_studio/model/tunnel.yaml`) describes the
OUTSIDE of the metal; the fluid fills what is left inside the wall, so every ring is moved in by the wall thickness (sharp corners
kept). Rings are sampled by casting rays from the centre line, one per ring angle, so ring k at one station lines up with ring k
at the next and the surface can be joined with quads. The model's openings (grille slot, service hole) are not cut: the hole is
closed in the model and the slot is plugged by the grille, so the clean domain is a closed duct. Flow runs along +y from the start
face (patch `inlet`) to the end face (patch `outlet`); the rest is `walls`. Units: the functions take and return millimetres
unless the name says metres; the STL is written in metres.

The throat is a parameter: `throat_inside_mm` is the INSIDE (flow) diameter (owner, 2026-12-12: 690 mm), and the outline in the
tunnel spec is that plus two walls.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from shapely.geometry import LineString, Polygon

from scan_studio.tunnel import RING_POINTS, grille_boxes, ring_at, station_positions, strip_boxes
from tools import nozzle_analysis as na

MM = 1e-3                      # millimetres to metres
MAX_STATION_GAP_MM = 100.0     # no two rings further apart than this, so no triangle is a long sliver
MIN_STATION_GAP_MM = 1.0       # stations closer than this are merged
RAY_LENGTH_MM = 5000.0
RING_PROBE_COUNT = 8           # wall points around a ring used for the ring-average pressure
PATCHES = ("inlet", "outlet", "walls")


def spec_with_throat(spec: dict, throat_inside_mm: float) -> dict:
    """A copy of the tunnel spec whose throat has the given INSIDE diameter (its outline is two walls more)."""
    return na.with_throat_outline(spec, throat_inside_mm + 2 * spec["wall"])


def inner_polygon(spec: dict, u_mm: float) -> Polygon:
    """The flow cross-section at u: the outline moved in by the wall, sharp corners kept."""
    return Polygon(ring_at(spec, u_mm)).buffer(-spec["wall"], join_style="mitre", mitre_limit=10.0)


def inner_ring(spec: dict, u_mm: float) -> np.ndarray:
    """(RING_POINTS, 2) points (x, z) of the flow cross-section, one per ring angle, found by rays from the centre line."""
    polygon = inner_polygon(spec, u_mm)
    if not polygon.contains(Polygon([(-1, -1), (1, -1), (1, 1), (-1, 1)])):
        raise ValueError(f"the centre line is not inside the flow cross-section at u = {u_mm} mm")
    points = np.zeros((RING_POINTS, 2))
    for k, angle in enumerate(np.arange(RING_POINTS) * (2 * np.pi / RING_POINTS)):
        points[k] = _wall_point(polygon, angle, f"ray {k} at u = {u_mm} mm")
    return points


def _wall_point(polygon: Polygon, angle: float, what: str) -> np.ndarray:
    """Where a ray from the centre line at `angle` (in the x, z plane) meets the boundary of the polygon (mm)."""
    ray = LineString([(0.0, 0.0), (RAY_LENGTH_MM * np.cos(angle), RAY_LENGTH_MM * np.sin(angle))])
    hit = ray.intersection(polygon.exterior)
    candidates = [np.array(p.coords[0]) for p in getattr(hit, "geoms", [hit]) if not p.is_empty]
    if not candidates:
        raise ValueError(f"{what} found no wall")
    return max(candidates, key=np.linalg.norm)


def stations_mm(spec: dict) -> list[float]:
    """Ring positions along the tunnel: the model's own stations plus extra rings so no gap exceeds MAX_STATION_GAP_MM."""
    marks = set(station_positions(spec)) | {float(x) for x in np.arange(0.0, spec["length"], MAX_STATION_GAP_MM)}
    marks.add(float(spec["length"]))
    merged: list[float] = []
    for u in sorted(marks):
        if not merged or u - merged[-1] >= MIN_STATION_GAP_MM:
            merged.append(u)
    merged[-1] = float(spec["length"])
    return merged


@dataclass
class Domain:
    """A closed flow domain: vertices in metres, triangles, and the patch name of each triangle."""
    vertices: np.ndarray
    faces: np.ndarray
    face_patch: list
    stations_mm: list
    inlet_area_m2: float
    outlet_area_m2: float

    def patch_faces(self, patch: str) -> np.ndarray:
        mask = np.array([name == patch for name in self.face_patch])
        return self.faces[mask]


def build_domain(spec: dict, throat_inside_mm: float = na.OWNER_THROAT_INSIDE_MM) -> Domain:
    """The closed inside surface of the tunnel with the given throat (INSIDE diameter, mm), in metres."""
    spec = spec_with_throat(spec, throat_inside_mm)
    us = stations_mm(spec)
    count = RING_POINTS
    vertices = []
    for u in us:
        ring = inner_ring(spec, u)
        vertices.append(np.column_stack([ring[:, 0], np.full(count, u), ring[:, 1]]))
    vertices = np.vstack(vertices) * MM
    faces, patches = [], []
    for i in range(len(us) - 1):
        for k in range(count):
            a, b = i * count + k, i * count + (k + 1) % count
            c, d = (i + 1) * count + k, (i + 1) * count + (k + 1) % count
            faces += [(a, c, b), (b, c, d)]          # the same winding as the tunnel shell: normals point away from the centre line
            patches += ["walls", "walls"]
    centres = []
    for end, patch, ring_start in ((0, "inlet", 0), (len(us) - 1, "outlet", (len(us) - 1) * count)):
        centre = len(vertices) + len(centres)
        centres.append([0.0, us[end] * MM, 0.0])
        for k in range(count):
            p, q = ring_start + k, ring_start + (k + 1) % count
            faces.append((centre, p, q) if patch == "inlet" else (centre, q, p))     # inlet normal -y, outlet normal +y
            patches.append(patch)
    vertices = np.vstack([vertices, np.array(centres)])
    return Domain(vertices, np.array(faces, dtype=int), patches, us,
                  inner_polygon(spec, us[0]).area * MM ** 2, inner_polygon(spec, us[-1]).area * MM ** 2)


def obstacle_meshes(spec: dict) -> list:
    """The corner plates and the flow grille (clean-tunnel step 3e adds them): [(corners in metres, triangle faces)]."""
    return [(corners * MM, faces) for corners, faces in strip_boxes(spec) + grille_boxes(spec)]


def _facet(points: np.ndarray) -> str:
    normal = np.cross(points[1] - points[0], points[2] - points[0])
    length = np.linalg.norm(normal)
    normal = normal / length if length > 0 else normal
    body = "\n".join(f"      vertex {p[0]:.7g} {p[1]:.7g} {p[2]:.7g}" for p in points)
    return f"  facet normal {normal[0]:.7g} {normal[1]:.7g} {normal[2]:.7g}\n    outer loop\n{body}\n    endloop\n  endfacet\n"


def write_stl(path: Path, domain: Domain, obstacles: list | None = None) -> None:
    """ASCII STL with one `solid` per patch (inlet, outlet, walls), and the obstacles, if any, as extra `walls` triangles."""
    chunks = []
    for patch in PATCHES:
        facets = [_facet(domain.vertices[f]) for f in domain.patch_faces(patch)]
        if patch == "walls" and obstacles:
            facets += [_facet(corners[list(f)]) for corners, faces in obstacles for f in faces]
        chunks.append(f"solid {patch}\n{''.join(facets)}endsolid {patch}\n")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(chunks), encoding="ascii")


# ---- taps and areas -----------------------------------------------------------------------------------------

def tap_points_m(spec: dict, taps: dict) -> dict:
    """Tap positions (scan frame, mm) moved into the tunnel frame, in metres: {'p1': (x, y, z), 'p2': (x, y, z)}."""
    ax, az = spec["axis_scan_xz"]
    return {name: ((xyz[0] - ax) * MM, (xyz[1] - spec["start_scan_y"]) * MM, (xyz[2] - az) * MM) for name, xyz in taps.items()}


def ring_wall_points_m(spec: dict, u_mm: float, count: int = RING_PROBE_COUNT) -> list:
    """`count` points on the wall all round the cross-section at u, in metres (for the ring-average pressure)."""
    ring = inner_ring(spec, u_mm)
    step = RING_POINTS // count
    return [(ring[k, 0] * MM, u_mm * MM, ring[k, 1] * MM) for k in range(0, RING_POINTS, step)]


def wall_line_points_m(spec: dict, tap_xz_m: tuple, us_mm: list) -> list:
    """Wall points along the tunnel at the azimuth of a tap (the ray from the centre line through it), in metres.
    Used to see how the wall pressure, and so C, changes if a tap sits somewhere else along the wall."""
    angle = float(np.arctan2(tap_xz_m[1], tap_xz_m[0]))
    points = []
    for u in us_mm:
        x, z = _wall_point(inner_polygon(spec, u), angle, f"line at u = {u} mm")
        points.append((x * MM, u * MM, z * MM))
    return points


def line_areas_m2(spec: dict, us_mm: list) -> list:
    return [inner_polygon(spec, u).area * MM ** 2 for u in us_mm]


def tap_areas_m2(spec: dict, taps: dict, throat_inside_mm: float = na.OWNER_THROAT_INSIDE_MM) -> dict:
    """Flow area (m2) at the P1 and P2 taps with this throat, the same numbers `tools/nozzle_analysis.py` uses."""
    variant = spec_with_throat(spec, throat_inside_mm)
    u1, u2 = na.tap_u_mm(spec, taps["p1"]), na.tap_u_mm(spec, taps["p2"])
    return {"u1_mm": u1, "u2_mm": u2, "a1_m2": na.inside_flow_area_m2(variant, u1), "a2_m2": na.inside_flow_area_m2(variant, u2)}
