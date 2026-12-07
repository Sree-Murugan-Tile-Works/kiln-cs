"""The scanned duct section: load it, place it, mark the P1 / P2 pressure taps and measure the cross-section there.

Everything is in millimetres with Z up (the same frame as `duct_studio/model/duct.yaml`). Scan files are usually
metres with Y up (glTF), so `scan.yaml` says which, how the scan is placed, and the wall thickness.
All the geometry is done here, in Python; the browser only draws what this module returns.

`scan/scan.yaml` (all keys optional):

    file: 07_12_2026.glb     # default: the first .glb/.gltf/.obj/.stl/.ply/.dae in the folder
    units: m                 # units of the file: m, cm or mm
    up: y                    # which file axis points up: y (glTF) or z
    offset_mm: [0, 0, 0]     # placement: shift in model space
    rotate_deg: 0            # placement: turn about the vertical (Z) through the model origin, before the shift
    wall_mm: 5               # wall thickness of the metal duct (the scan shows the OUTSIDE surface)

`scan/taps.yaml`: `p1` and `p2`, each `[x, y, z]` in model millimetres or null.

The scan shows the outside of the metal duct, so a cut gives the OUTER area. The flow area is the outer outline
shrunk inward by `wall_mm`. This tool only reports areas: using one in the flow calculation is the owner's decision
(`calc_pv` is a legacy formula, see CLAUDE.md).
"""
from __future__ import annotations

import csv
import hashlib
import io
import os
import tempfile
import threading
import warnings
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import trimesh
import yaml
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree
import shapely
from shapely.geometry import MultiPoint, Point, Polygon

from .pointcloud import sample_points

SCAN_CONFIG_FILE = "scan.yaml"
TAPS_FILE = "taps.yaml"
TAP_NAMES = ("p1", "p2")
MESH_SUFFIXES = (".glb", ".gltf", ".obj", ".stl", ".ply", ".dae")
UNIT_TO_MM = {"m": 1000.0, "cm": 10.0, "mm": 1.0}
AXES = {"x": 0, "y": 1, "z": 2}
DEFAULT_WALL_MM = 5.0
# File axes (x, y, z) to model axes. glTF is Y up and looks down -Z, so (x, y, z) -> (x, -z, y);
# this is a rotation (no mirroring).
UP_ROTATION = {
    "y": np.array([[1.0, 0, 0], [0, 0, -1.0], [0, 1.0, 0]]),
    "z": np.eye(3),
}

# How a tap is measured (see project/duct-studio-scan-taps-plan.md).
PLANE_OFFSETS_MM = (-50.0, -25.0, 0.0, 25.0, 50.0)   # planes cut around the marker, along the duct axis
MARKER_TOLERANCE_MM = 50.0     # the outline that counts is the one passing this close to the marker
SLAB_MM = 20.0                 # thickness of the point-cloud slab used as a cross-check
LINK_MM = 150.0                # slab points closer than this belong to the same piece of the scan (walls slanted to
                               # the cut leave few points in a thin slab, so this is generous)
HULL_RATIO = 0.07              # 1 = convex hull; smaller follows the points more closely. 0.05 to 0.1 matched the real
                               # scan's mesh cut to about 2 %; much below that the outline tears
SLAB_CLOUD_POINTS = 300_000
AGREE_PERCENT = 3.0            # mesh cut and slab must agree within this, else a warning
SPREAD_WARN_PERCENT = 3.0      # five planes spread wider than this: a fitting or a gap is in the way
SIMPLIFY_MM = 1.0              # outline noise removed before shrinking by the wall


class ScanError(ValueError):
    """The scan folder, a config file, the mesh file or a request cannot be used."""


@dataclass(frozen=True, eq=False)
class Scan:
    name: str
    path: Path
    base_meshes: list           # trimesh.Trimesh in model mm, NOT placed (what the browser shows, then moves)
    meshes: list                # the same, placed (for the point cloud)
    geometry: trimesh.Trimesh   # the placed triangles as one plain mesh (for sections)
    config: dict
    placement: np.ndarray       # 4x4: base frame to placed frame
    base_key: tuple             # identifies the file and its units / up

    @property
    def bounds_mm(self) -> list:
        return self.geometry.bounds.round(1).tolist()

    @property
    def centre_mm(self) -> list:
        return self.geometry.bounds.mean(axis=0).round(1).tolist()

    @property
    def triangles(self) -> int:
        return len(self.geometry.faces)


# ---------------------------------------------------------------- config

def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and np.isfinite(value)


def load_scan_config(scan_dir: Path) -> dict:
    """Read and check `scan.yaml` (missing file = all defaults)."""
    path = Path(scan_dir) / SCAN_CONFIG_FILE
    raw = {}
    if path.exists():
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            raise ScanError(f"{SCAN_CONFIG_FILE}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ScanError(f"{SCAN_CONFIG_FILE}: expected key: value pairs")
    unknown = set(raw) - {"file", "units", "up", "offset_mm", "rotate_deg", "wall_mm"}
    if unknown:
        raise ScanError(f"{SCAN_CONFIG_FILE}: unknown keys {sorted(unknown)}")
    config = {"file": raw.get("file"), "units": raw.get("units", "m"), "up": raw.get("up", "y"),
              "offset_mm": raw.get("offset_mm", [0, 0, 0]), "rotate_deg": raw.get("rotate_deg", 0),
              "wall_mm": raw.get("wall_mm", DEFAULT_WALL_MM)}
    if config["units"] not in UNIT_TO_MM:
        raise ScanError(f"{SCAN_CONFIG_FILE}: units must be one of {sorted(UNIT_TO_MM)}, not {config['units']!r}")
    if config["up"] not in UP_ROTATION:
        raise ScanError(f"{SCAN_CONFIG_FILE}: up must be 'y' or 'z', not {config['up']!r}")
    offset = config["offset_mm"]
    if not isinstance(offset, list) or len(offset) != 3 or not all(_is_number(v) for v in offset):
        raise ScanError(f"{SCAN_CONFIG_FILE}: offset_mm must be three numbers [x, y, z]")
    if not _is_number(config["rotate_deg"]):
        raise ScanError(f"{SCAN_CONFIG_FILE}: rotate_deg must be a number")
    if not _is_number(config["wall_mm"]) or config["wall_mm"] < 0:
        raise ScanError(f"{SCAN_CONFIG_FILE}: wall_mm must be a number of zero or more")
    config["offset_mm"] = [float(v) for v in offset]
    config["rotate_deg"] = float(config["rotate_deg"])
    config["wall_mm"] = float(config["wall_mm"])
    return config


def _write_atomic(path: Path, text: str) -> None:
    """Write through a temporary file so a crash or a second reader never sees half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.replace(temp, path)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def save_scan_config(scan_dir: Path | str, config: dict) -> None:
    """Write `scan.yaml` (comments in the old file are not kept)."""
    scan_dir = Path(scan_dir)
    keys = ("file", "units", "up", "offset_mm", "rotate_deg", "wall_mm")
    body = {k: config[k] for k in keys if config.get(k) is not None}
    body["offset_mm"] = [round(float(v), 3) for v in body["offset_mm"]]
    body["rotate_deg"] = round(float(body["rotate_deg"]), 4)
    text = "# The scanned duct section. Written by Scan Studio; see scan_studio/scan.py for the keys.\n"
    _write_atomic(scan_dir / SCAN_CONFIG_FILE, text + yaml.safe_dump(body, sort_keys=False))
    load_scan_config(scan_dir)   # fail now, not at the next load, if what was written cannot be read back


def _find_mesh_file(scan_dir: Path, config: dict) -> Path | None:
    if config["file"]:
        path = Path(scan_dir) / config["file"]
        if path.parent.resolve() != Path(scan_dir).resolve():
            raise ScanError(f"{SCAN_CONFIG_FILE}: file must be a name inside the scan folder")
        if not path.is_file():
            raise ScanError(f"{SCAN_CONFIG_FILE}: file {config['file']!r} not found in the scan folder")
        return path
    candidates = sorted(p for p in Path(scan_dir).glob("*") if p.suffix.lower() in MESH_SUFFIXES)
    return candidates[0] if candidates else None


def rotation_z(degrees: float) -> np.ndarray:
    """3x3 rotation about the vertical axis, counter-clockwise seen from above."""
    c, s = np.cos(np.radians(degrees)), np.sin(np.radians(degrees))
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def base_matrix(config: dict) -> np.ndarray:
    """4x4 from the file's coordinates to model millimetres, Z up, before placement."""
    matrix = np.eye(4)
    matrix[:3, :3] = UP_ROTATION[config["up"]] * UNIT_TO_MM[config["units"]]
    return matrix


def placement_matrix(config: dict) -> np.ndarray:
    """4x4 placement: turn about the vertical through the origin, then shift."""
    matrix = np.eye(4)
    matrix[:3, :3] = rotation_z(config["rotate_deg"])
    matrix[:3, 3] = config["offset_mm"]
    return matrix


# ---------------------------------------------------------------- loading

_lock = threading.RLock()   # the server is threaded and every cache below is shared: one load, move or save at a time
_base_cache: dict = {}    # the file as loaded, in base millimetres (placing the scan does not reload it)
_scan_cache: dict = {}    # the last Scan built, keyed by file, modification time and config


def _load_base(path: Path, config: dict):
    key = (str(path), path.stat().st_mtime_ns, config["units"], config["up"])
    if _base_cache.get("key") == key:
        return key, _base_cache["meshes"]
    try:
        loaded = trimesh.load(str(path), force="scene")
    except Exception as exc:   # trimesh raises many kinds of errors for unreadable files
        raise ScanError(f"cannot read {path.name}: {exc}") from exc
    meshes = [g for g in loaded.dump() if isinstance(g, trimesh.Trimesh) and len(g.faces)]
    if not meshes:
        raise ScanError(f"{path.name} holds no triangle mesh (a bare point cloud has no surface to cut)")
    matrix = base_matrix(config)
    for mesh in meshes:
        mesh.apply_transform(matrix)
    _base_cache.clear()
    _base_cache.update(key=key, meshes=meshes)
    return key, meshes


def _moved_mesh(mesh: trimesh.Trimesh, matrix: np.ndarray) -> trimesh.Trimesh:
    """The mesh with every vertex moved by `matrix`. The texture is shared, not copied: a scan texture is several MB
    and a copy per move ran the server out of memory."""
    return trimesh.Trimesh(vertices=trimesh.transform_points(mesh.vertices, matrix), faces=mesh.faces,
                           visual=mesh.visual, process=False)


def load_scan(scan_dir: Path | str) -> Scan | None:
    """The scan in model space, or None when the folder holds no mesh file."""
    with _lock:
        return _load_scan_locked(Path(scan_dir))


def _load_scan_locked(scan_dir: Path) -> Scan | None:
    config = load_scan_config(scan_dir)
    path = _find_mesh_file(scan_dir, config)
    if path is None:
        return None
    key = (str(path), path.stat().st_mtime_ns, repr(config))
    if _scan_cache.get("key") == key:
        return _scan_cache["scan"]
    base_key, base_meshes = _load_base(path, config)
    placement = placement_matrix(config)
    placed = [_moved_mesh(mesh, placement) for mesh in base_meshes]
    geometry = trimesh.util.concatenate([trimesh.Trimesh(m.vertices, m.faces, process=False) for m in placed])
    scan = Scan(name=path.stem, path=path, base_meshes=base_meshes, meshes=placed, geometry=geometry,
                config=config, placement=placement, base_key=base_key)
    _scan_cache.update(key=key, scan=scan)
    return scan


# ---------------------------------------------------------------- placement

def composed_config(config: dict, centre_mm, shift_mm, turn_deg: float) -> dict:
    """The config after moving the placed scan: turn it about the vertical through `centre_mm`, then shift it.

    With M = T(o) Rz(t) (the current placement) and D = T(d + c - Rz(r) c) Rz(r) (the move), D M = T(o') Rz(t + r),
    where o' = Rz(r) o + d + c - Rz(r) c.
    """
    if not all(_is_number(v) for v in [*shift_mm, turn_deg]) or len(shift_mm) != 3:
        raise ScanError("a move needs three shifts and a turn, all finite numbers")
    rot = rotation_z(turn_deg)
    centre = np.array([centre_mm[0], centre_mm[1], 0.0])
    offset = rot @ np.array(config["offset_mm"]) + np.array(shift_mm) + centre - rot @ centre
    moved = dict(config)
    moved["offset_mm"] = [float(v) for v in offset]
    moved["rotate_deg"] = float((config["rotate_deg"] + turn_deg) % 360.0)
    return moved


def move_scan(scan_dir: Path | str, shift_mm, turn_deg: float = 0.0) -> Scan:
    """Move the scan by a shift and a turn (about the vertical through its own centre), save, and reload it."""
    with _lock:   # read, change and write as one step, or two quick clicks would overwrite each other
        scan = load_scan(scan_dir)
        if scan is None:
            raise ScanError("no scan file in the scan folder")
        save_scan_config(scan_dir, composed_config(scan.config, scan.centre_mm, shift_mm, turn_deg))
        return load_scan(scan_dir)


def set_placement(scan_dir: Path | str, offset_mm, rotate_deg: float) -> Scan:
    """Set the placement outright (offset in model mm, turn in degrees), save, and reload."""
    with _lock:
        scan = load_scan(scan_dir)
        if scan is None:
            raise ScanError("no scan file in the scan folder")
        config = dict(scan.config, offset_mm=list(offset_mm), rotate_deg=rotate_deg)
        if len(config["offset_mm"]) != 3 or not all(_is_number(v) for v in [*config["offset_mm"], rotate_deg]):
            raise ScanError("placement needs offset_mm [x, y, z] and rotate_deg, all finite numbers")
        save_scan_config(scan_dir, config)
        return load_scan(scan_dir)


def set_wall(scan_dir: Path | str, wall_mm: float) -> Scan:
    with _lock:
        scan = load_scan(scan_dir)
        if scan is None:
            raise ScanError("no scan file in the scan folder")
        if not _is_number(wall_mm) or wall_mm < 0:
            raise ScanError("wall_mm must be a number of zero or more")
        save_scan_config(scan_dir, dict(scan.config, wall_mm=float(wall_mm)))
        return load_scan(scan_dir)


# ---------------------------------------------------------------- taps

def load_taps(scan_dir: Path | str) -> dict:
    """The saved P1 / P2 markers: {"p1": [x, y, z] | None, "p2": ...}."""
    path = Path(scan_dir) / TAPS_FILE
    raw = {}
    if path.exists():
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            raise ScanError(f"{TAPS_FILE}: {exc}") from exc
    return check_taps(raw, TAPS_FILE)


def check_taps(raw, label: str = "taps") -> dict:
    if not isinstance(raw, dict):
        raise ScanError(f"{label}: expected p1 and p2")
    unknown = set(raw) - set(TAP_NAMES)
    if unknown:
        raise ScanError(f"{label}: unknown keys {sorted(unknown)}")
    taps = {}
    for name in TAP_NAMES:
        value = raw.get(name)
        if value is not None and (not isinstance(value, (list, tuple)) or len(value) != 3
                                  or not all(_is_number(v) for v in value)):
            raise ScanError(f"{label}: {name} must be [x, y, z] in millimetres or null")
        taps[name] = None if value is None else [round(float(v), 2) for v in value]
    return taps


def save_taps(scan_dir: Path | str, taps) -> dict:
    taps = check_taps(taps)
    text = "# P1 and P2 pressure taps, model millimetres (Z up). Written by Scan Studio.\n"
    _write_atomic(Path(scan_dir) / TAPS_FILE, text + yaml.safe_dump(taps, sort_keys=False))
    return taps


# ---------------------------------------------------------------- sections

def _unit(vector) -> np.ndarray:
    vector = np.asarray(vector, dtype=float)
    length = np.linalg.norm(vector)
    if not length > 0 or not np.isfinite(length):
        raise ScanError("the cut direction must be a non-zero vector")
    return vector / length


def duct_axis(scan: Scan) -> np.ndarray:
    """Direction of the duct: the principal axis of the scan's vertices (sign made positive on its biggest part)."""
    vertices = scan.geometry.vertices
    step = max(1, len(vertices) // 50_000)
    sample = vertices[::step] - vertices[::step].mean(axis=0)
    _values, vectors = np.linalg.eigh(np.cov(sample.T))
    axis = vectors[:, -1]
    return axis if axis[np.argmax(np.abs(axis))] > 0 else -axis


def resolve_axis(scan: Scan, axis) -> np.ndarray:
    """A unit normal for the cut plane: 'x' / 'y' / 'z', 'fit' (the duct's own axis) or an [x, y, z] list."""
    if isinstance(axis, str):
        if axis == "fit":
            return duct_axis(scan)
        if axis in AXES:
            normal = np.zeros(3)
            normal[AXES[axis]] = 1.0
            return normal
        raise ScanError(f"axis must be x, y, z or fit, not {axis!r}")
    return _unit(axis)


def _plane_polygons(geometry: trimesh.Trimesh, origin, normal):
    """Shapely polygons of the closed outlines the plane makes, the 2D->3D matrix, and the count of open lines."""
    path = geometry.section(plane_origin=origin, plane_normal=normal)
    if path is None:
        return [], None, 0
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")   # shapely warns about degenerate scan slivers; they have no area anyway
        planar, to_3d = path.to_2D()
        polygons = list(planar.polygons_full)
    return polygons, to_3d, sum(1 for e in planar.entities if not e.closed)


def _to_3d(points_2d, to_3d: np.ndarray) -> list:
    """Closed outline of 2D points back to 3D model mm, rounded to 0.1 mm."""
    xy = np.asarray(points_2d)
    homogeneous = np.column_stack([xy, np.zeros(len(xy)), np.ones(len(xy))])
    return (homogeneous @ to_3d.T)[:, :3].round(1).tolist()


def section_plane(scan: Scan, origin, normal) -> dict:
    """Cut the scan with a plane and measure what the cut crosses.

    Returns the closed shapes (outline, holes, area), their total area (holes subtracted), and how many cut lines
    stayed open (a gap in the scan; open lines are not counted, so a gap makes the area read low).
    """
    result = {"shapes": [], "area_mm2": 0.0, "open_paths": 0}
    polygons, to_3d, open_paths = _plane_polygons(scan.geometry, origin, normal)
    shapes = [{"area_mm2": round(float(p.area), 1),
               "outline": _to_3d(p.exterior.coords, to_3d),
               "holes": [_to_3d(h.coords, to_3d) for h in p.interiors]} for p in polygons]
    shapes.sort(key=lambda s: -s["area_mm2"])
    result.update(shapes=shapes, area_mm2=round(sum(s["area_mm2"] for s in shapes), 1), open_paths=open_paths)
    if shapes:
        result["equivalent_diameter_mm"] = round(float(np.sqrt(4 * shapes[0]["area_mm2"] / np.pi)), 1)
    return result


def section(scan: Scan, axis: str, at_mm: float) -> dict:
    """Cut the scan with the plane `axis = at_mm` (axis x, y or z)."""
    if axis not in AXES:
        raise ScanError(f"axis must be x, y or z, not {axis!r}")
    if not np.isfinite(at_mm):
        raise ScanError("position must be a finite number")
    normal = resolve_axis(scan, axis)
    result = section_plane(scan, normal * at_mm, normal)
    return {"axis": axis, "at_mm": float(at_mm), **result}


# ---------------------------------------------------------------- tap areas

def _shrink(polygon: Polygon, wall_mm: float, simplify: bool = True) -> Polygon | None:
    """The outline moved inward by the wall (exact for a rectangle: mitred corners); None if nothing is left.

    A raw scan outline is simplified first (its noise would otherwise be offset too); a clean fitted ring is not."""
    if not wall_mm:
        return polygon
    cleaned = polygon.simplify(SIMPLIFY_MM) if simplify else polygon
    inner = cleaned.buffer(-wall_mm, join_style="mitre", mitre_limit=2.0)
    if inner.is_empty:
        return None
    return max(inner.geoms, key=lambda g: g.area) if inner.geom_type == "MultiPolygon" else inner


def _plane_basis(normal: np.ndarray):
    """Two unit vectors that span the plane perpendicular to `normal`."""
    helper = np.array([0.0, 0.0, 1.0]) if abs(normal[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    u = _unit(np.cross(normal, helper))
    return u, np.cross(normal, u)


def _measure_polygon(polygon: Polygon, wall_mm: float) -> dict:
    """Outer area of an outline and the flow area inside it (measured when the scan has the inside too)."""
    outer = Polygon(polygon.exterior)
    holes = sorted((Polygon(h) for h in polygon.interiors), key=lambda h: -h.area)
    if holes and holes[0].area > 0.2 * outer.area:     # a real hole: the inner surface was scanned as well
        return {"outer": outer.area, "flow": holes[0].area, "flow_source": "measured inside surface"}
    inner = _shrink(outer, wall_mm)
    if inner is None:
        raise ScanError(f"a wall of {wall_mm} mm leaves no flow area inside this outline")
    return {"outer": outer.area, "flow": inner.area, "flow_source": f"outline shrunk by {wall_mm:g} mm"}


def _marker_plane_shape(scan: Scan, point: np.ndarray, origin: np.ndarray, normal: np.ndarray):
    """(polygon in the plane's 2D frame, 2D->3D matrix, open line count) of the outline the marker lies on."""
    polygons, to_3d, open_paths = _plane_polygons(scan.geometry, origin, normal)
    if not polygons:
        return None, to_3d, open_paths
    in_plane = point - normal * float((point - origin) @ normal)
    marker = Point((np.linalg.inv(to_3d) @ np.append(in_plane, 1.0))[:2])
    nearest = min(polygons, key=lambda p: p.exterior.distance(marker))
    return (nearest if nearest.exterior.distance(marker) <= MARKER_TOLERANCE_MM else None), to_3d, open_paths


_cloud_cache: dict = {}   # the sampled cloud of the last scan, so the two taps do not sample twice


def _slab_cloud(scan: Scan) -> np.ndarray:
    key = (scan.base_key, repr(scan.config))
    with _lock:
        if _cloud_cache.get("key") != key:
            points, _normals, _colors = sample_points(scan.meshes, SLAB_CLOUD_POINTS, seed=0, use_color=False)
            _cloud_cache.clear()
            _cloud_cache.update(key=key, points=points)
        return _cloud_cache["points"]


def _slab_hull(scan: Scan, point: np.ndarray, normal: np.ndarray):
    """(hull polygon in plane coordinates, the plane basis, slab point count): the cloud points within a thin slab
    around the marker's plane, only the piece of the scan that is joined to the marker, then their concave hull (a convex hull would
    overestimate a duct whose outline is not convex)."""
    cloud = _slab_cloud(scan)
    slab = cloud[np.abs((cloud - point) @ normal) <= SLAB_MM / 2]
    u, v = _plane_basis(normal)
    flat = np.column_stack([(slab - point) @ u, (slab - point) @ v])
    if len(flat) < 3:
        raise ScanError("too few scan points near the marker to measure a cross-section")
    start = int(np.argmin(np.linalg.norm(flat, axis=1)))
    if np.linalg.norm(flat[start]) > MARKER_TOLERANCE_MM:
        raise ScanError("the marker is not on the scan (no scan points within "
                        f"{MARKER_TOLERANCE_MM:g} mm of it)")
    pairs = np.array(sorted(cKDTree(flat).query_pairs(LINK_MM)))
    if len(pairs):
        graph = coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(len(flat),) * 2)
        _count, labels = connected_components(graph, directed=False)
        flat = flat[labels == labels[start]]
    hull = shapely.concave_hull(MultiPoint(flat), ratio=HULL_RATIO)
    if hull.geom_type != "Polygon" or hull.area <= 0:
        raise ScanError("the scan points near the marker do not form an area")
    return hull, (u, v), len(flat)


def _median(values) -> float:
    return float(np.median(values))


def tap_area(scan: Scan, point, axis="y", wall_mm: float | None = None) -> dict:
    """Cross-section area at a tap marker.

    The plane is perpendicular to `axis` ('x' / 'y' / 'z' or 'fit' for the duct's own direction) through the marker.
    Five planes are cut (the marker's and +-25 and +-50 mm along the axis) and the MEDIAN is reported with the spread,
    so a tap fitting or weld bead at one plane cannot move the answer. A thin slab of the sampled cloud gives a
    cross-check; where the mesh cut finds no closed outline (a gap in the scan) the slab is used instead.
    The outer area is what the scan measures; the flow area is the outline shrunk inward by the wall.
    """
    point = np.asarray(point, dtype=float)
    if point.shape != (3,) or not np.all(np.isfinite(point)):
        raise ScanError("the marker must be three finite numbers [x, y, z]")
    wall = scan.config["wall_mm"] if wall_mm is None else float(wall_mm)
    if not wall >= 0:
        raise ScanError("wall_mm must be zero or more")
    normal = resolve_axis(scan, axis)
    warnings_out, readings, outline = [], [], None
    for offset in PLANE_OFFSETS_MM:
        origin = point + normal * offset
        polygon, to_3d, open_paths = _marker_plane_shape(scan, point, origin, normal)
        if polygon is None:
            warnings_out.append(f"no closed outline at {offset:+.0f} mm" + (f" ({open_paths} open lines)" if open_paths else ""))
            continue
        readings.append(_measure_polygon(polygon, wall))
        if offset == 0.0:
            outline = _to_3d(polygon.exterior.coords, to_3d)
    result = {"point_mm": point.round(2).tolist(), "axis": normal.round(5).tolist(), "wall_mm": wall,
              "planes_used": len(readings), "planes_total": len(PLANE_OFFSETS_MM)}
    hull = hull_basis = None
    try:
        hull, hull_basis, slab_points = _slab_hull(scan, point, normal)
    except ScanError as exc:
        if not readings:
            raise
        warnings_out.append(f"slab cross-check not possible: {exc}")
    if readings:
        outer = [r["outer"] for r in readings]
        flow = [r["flow"] for r in readings]
        result.update(method="mesh section", outer_area_mm2=round(_median(outer), 1),
                      outer_min_mm2=round(min(outer), 1), outer_max_mm2=round(max(outer), 1),
                      flow_area_mm2=round(_median(flow), 1), flow_source=readings[0]["flow_source"],
                      spread_percent=round(100 * (max(outer) - min(outer)) / _median(outer), 2))
        if result["spread_percent"] > SPREAD_WARN_PERCENT:
            warnings_out.append(f"the {len(readings)} planes differ by {result['spread_percent']:.1f} %: "
                                "a fitting or a gap is near the marker, check the outline in the 3D view")
    if hull is not None:
        measured = _measure_polygon(Polygon(hull.exterior), wall)
        slab = {"outer_area_mm2": round(measured["outer"], 1), "flow_area_mm2": round(measured["flow"], 1),
                "points": slab_points}
        if readings:
            slab["difference_percent"] = round(100 * (measured["outer"] - result["outer_area_mm2"]) / result["outer_area_mm2"], 2)
            if abs(slab["difference_percent"]) > AGREE_PERCENT:
                warnings_out.append(f"the point-cloud slab differs from the mesh cut by {slab['difference_percent']:+.1f} %")
        else:
            result.update(method="point-cloud slab (the mesh cut found no closed outline: a gap in the scan)",
                          outer_area_mm2=slab["outer_area_mm2"], flow_area_mm2=slab["flow_area_mm2"],
                          outer_min_mm2=slab["outer_area_mm2"], outer_max_mm2=slab["outer_area_mm2"],
                          flow_source=measured["flow_source"], spread_percent=0.0)
            u, v = hull_basis
            outline = [(point + u * x + v * y).round(1).tolist() for x, y in hull.exterior.coords]
        result["slab"] = slab
    result["equivalent_diameter_mm"] = round(float(np.sqrt(4 * result["flow_area_mm2"] / np.pi)), 1)
    result["outline"] = outline
    result["warnings"] = warnings_out
    return result


def taps_report(scan: Scan, taps: dict, axis="y", wall_mm: float | None = None) -> dict:
    """Areas at both taps, the distance between them and the ratio of their flow areas."""
    report = {"taps": {}}
    for name in TAP_NAMES:
        if taps.get(name) is None:
            report["taps"][name] = {"error": "not marked yet"}
            continue
        try:
            report["taps"][name] = tap_area(scan, taps[name], axis, wall_mm)
        except ScanError as exc:
            report["taps"][name] = {"error": str(exc)}
    p1, p2 = report["taps"]["p1"], report["taps"]["p2"]
    if taps.get("p1") and taps.get("p2"):
        delta = np.array(taps["p2"]) - np.array(taps["p1"])
        report["distance_mm"] = round(float(np.linalg.norm(delta)), 1)
        report["distance_along_axis_mm"] = round(float(abs(delta @ resolve_axis(scan, axis))), 1)
    if "flow_area_mm2" in p1 and "flow_area_mm2" in p2:
        report["flow_area_ratio_p2_p1"] = round(p2["flow_area_mm2"] / p1["flow_area_mm2"], 4)
    return report


def report_csv(report: dict) -> str:
    """The report as CSV text: one row per tap."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["tap", "x_mm", "y_mm", "z_mm", "outer_area_mm2", "flow_area_mm2", "equivalent_diameter_mm",
                     "spread_percent", "planes_used", "method", "warnings"])
    for name in TAP_NAMES:
        tap = report["taps"][name]
        if "error" in tap:
            writer.writerow([name, "", "", "", "", "", "", "", "", tap["error"], ""])
            continue
        writer.writerow([name, *tap["point_mm"], tap["outer_area_mm2"], tap["flow_area_mm2"],
                         tap["equivalent_diameter_mm"], tap["spread_percent"], tap["planes_used"], tap["method"],
                         "; ".join(tap["warnings"])])
    if "distance_along_axis_mm" in report:
        writer.writerow([])
        writer.writerow(["distance_along_axis_mm", report["distance_along_axis_mm"]])
        writer.writerow(["distance_mm", report["distance_mm"]])
    if "flow_area_ratio_p2_p1" in report:
        writer.writerow(["flow_area_ratio_p2_p1", report["flow_area_ratio_p2_p1"]])
    return out.getvalue()


# ---------------------------------------------------------------- browser files

_glb_cache: dict = {}


def to_glb(scan: Scan) -> bytes:
    """The scan as a GLB for the browser: model axes (Z up), metres inside the file (as glTF wants), NOT placed.

    The page applies the placement matrix itself, so moving the scan never rebuilds or re-downloads this (big) file.
    """
    with _lock:
        if _glb_cache.get("key") == scan.base_key:
            return _glb_cache["data"]
        exported = trimesh.Scene()
        for index, mesh in enumerate(scan.base_meshes):
            exported.add_geometry(_moved_mesh(mesh, np.diag([0.001, 0.001, 0.001, 1.0])), geom_name=f"scan_{index}")
        data = exported.export(file_type="glb")
        _glb_cache.clear()
        _glb_cache.update(key=scan.base_key, data=data)
        return data


def version(scan: Scan) -> str:
    """A short id that changes when the scan file (or its units / up) changes: the browser cache tag of the GLB."""
    return hashlib.sha1(repr(scan.base_key).encode()).hexdigest()[:16]


def info(scan: Scan | None, taps: dict | None = None) -> dict:
    if scan is None:
        return {"available": False}
    return {"available": True, "name": scan.name, "file": scan.path.name, "bounds_mm": scan.bounds_mm,
            "centre_mm": scan.centre_mm, "triangles": scan.triangles, "units": scan.config["units"],
            "up": scan.config["up"], "offset_mm": scan.config["offset_mm"], "rotate_deg": scan.config["rotate_deg"],
            "wall_mm": scan.config["wall_mm"], "placement": scan.placement.round(6).ravel().tolist(),
            "taps": taps if taps is not None else {name: None for name in TAP_NAMES}, "version": version(scan)}
