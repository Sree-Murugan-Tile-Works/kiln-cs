"""The scanned duct section (from a Poly scan): load it into Duct Studio space, cut cross-sections, export a GLB.

Duct Studio space is millimetres with Z up (the same as `model/duct.yaml`). Scan files are usually metres with
Y up (glTF) so `scan.yaml` says which, and can shift the scan to line it up with the model.
Everything in this module works on the converted meshes, so the browser, the section areas and the exported
point clouds always agree.

`scan/scan.yaml` (all keys optional):

    file: 10_11_2026.glb     # default: the first .glb/.gltf/.obj/.stl/.ply/.dae in the folder
    units: m                 # units of the file: m, cm or mm
    up: y                    # which file axis points up: y (glTF) or z
    offset_mm: [0, 0, 0]     # shift in Duct Studio space, to line the scan up with the model
"""
from __future__ import annotations

import hashlib
import warnings
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import trimesh
import yaml

SCAN_CONFIG_FILE = "scan.yaml"
MESH_SUFFIXES = (".glb", ".gltf", ".obj", ".stl", ".ply", ".dae")
UNIT_TO_MM = {"m": 1000.0, "cm": 10.0, "mm": 1.0}
AXES = {"x": 0, "y": 1, "z": 2}
# File axes (x, y, z) to Duct Studio axes. glTF is Y up and looks down -Z, so (x, y, z) -> (x, -z, y);
# this is a rotation (no mirroring), the same one `coords.js` uses between the scene and the spec.
UP_ROTATION = {
    "y": np.array([[1.0, 0, 0], [0, 0, -1.0], [0, 1.0, 0]]),
    "z": np.eye(3),
}


class ScanError(ValueError):
    """The scan folder, the scan.yaml or the mesh file cannot be used."""


@dataclass(frozen=True)
class Scan:
    name: str
    path: Path
    meshes: list          # trimesh.Trimesh in Duct Studio space, with colours / textures (for the point cloud, GLB)
    geometry: trimesh.Trimesh   # the same triangles as one plain mesh (for sections)
    config: dict

    @property
    def bounds_mm(self) -> list:
        return self.geometry.bounds.round(1).tolist()

    @property
    def triangles(self) -> int:
        return len(self.geometry.faces)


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
    unknown = set(raw) - {"file", "units", "up", "offset_mm"}
    if unknown:
        raise ScanError(f"{SCAN_CONFIG_FILE}: unknown keys {sorted(unknown)}")
    config = {"file": raw.get("file"), "units": raw.get("units", "m"), "up": raw.get("up", "y"),
              "offset_mm": raw.get("offset_mm", [0, 0, 0])}
    if config["units"] not in UNIT_TO_MM:
        raise ScanError(f"{SCAN_CONFIG_FILE}: units must be one of {sorted(UNIT_TO_MM)}, not {config['units']!r}")
    if config["up"] not in UP_ROTATION:
        raise ScanError(f"{SCAN_CONFIG_FILE}: up must be 'y' or 'z', not {config['up']!r}")
    offset = config["offset_mm"]
    if (not isinstance(offset, list) or len(offset) != 3
            or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in offset)):
        raise ScanError(f"{SCAN_CONFIG_FILE}: offset_mm must be three numbers [x, y, z]")
    config["offset_mm"] = [float(v) for v in offset]
    return config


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


def scan_to_spec_matrix(config: dict) -> np.ndarray:
    """4x4 matrix from the file's coordinates to Duct Studio millimetres, Z up."""
    matrix = np.eye(4)
    matrix[:3, :3] = UP_ROTATION[config["up"]] * UNIT_TO_MM[config["units"]]
    matrix[:3, 3] = config["offset_mm"]
    return matrix


_cache: dict = {}   # one entry: the last scan loaded, keyed by file, modification time and config


def load_scan(scan_dir: Path | str) -> Scan | None:
    """The scan in Duct Studio space, or None when the folder holds no mesh file."""
    scan_dir = Path(scan_dir)
    config = load_scan_config(scan_dir)
    path = _find_mesh_file(scan_dir, config)
    if path is None:
        return None
    key = (str(path), path.stat().st_mtime_ns, repr(config))
    if _cache.get("key") == key:
        return _cache["scan"]
    try:
        loaded = trimesh.load(str(path), force="scene")
    except Exception as exc:   # trimesh raises many kinds of errors for unreadable files
        raise ScanError(f"cannot read {path.name}: {exc}") from exc
    meshes = [g for g in loaded.dump() if isinstance(g, trimesh.Trimesh) and len(g.faces)]
    if not meshes:
        raise ScanError(f"{path.name} holds no triangle mesh (a bare point cloud has no surface to cut)")
    matrix = scan_to_spec_matrix(config)
    for mesh in meshes:
        mesh.apply_transform(matrix)
    geometry = trimesh.util.concatenate([trimesh.Trimesh(m.vertices, m.faces, process=False) for m in meshes])
    scan = Scan(name=path.stem, path=path, meshes=meshes, geometry=geometry, config=config)
    _cache.update(key=key, scan=scan)
    return scan


def _outline_points(ring, to_3d: np.ndarray) -> list:
    """Closed outline of a 2D polygon ring back to 3D (Duct Studio mm), rounded to 0.1 mm."""
    xy = np.asarray(ring.coords)
    homogeneous = np.column_stack([xy, np.zeros(len(xy)), np.ones(len(xy))])
    return (homogeneous @ to_3d.T)[:, :3].round(1).tolist()


def section(scan: Scan, axis: str, at_mm: float) -> dict:
    """Cut the scan with the plane `axis = at_mm` and measure what the cut crosses.

    Returns the closed shapes (outline, holes, area), their total area, and how many cut lines stayed open
    (a gap in the scan): open lines are not counted in the area, so a gap makes the area read low.
    """
    if axis not in AXES:
        raise ScanError(f"axis must be x, y or z, not {axis!r}")
    if not np.isfinite(at_mm):
        raise ScanError("position must be a finite number")
    normal = np.zeros(3)
    normal[AXES[axis]] = 1.0
    result = {"axis": axis, "at_mm": float(at_mm), "shapes": [], "area_mm2": 0.0, "open_paths": 0}
    path = scan.geometry.section(plane_origin=normal * at_mm, plane_normal=normal)
    if path is None:
        return result
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")   # shapely warns about degenerate scan slivers; they have no area anyway
        planar, to_3d = path.to_2D()
        polygons = planar.polygons_full
    shapes = [{"area_mm2": round(float(p.area), 1),
               "outline": _outline_points(p.exterior, to_3d),
               "holes": [_outline_points(h, to_3d) for h in p.interiors]} for p in polygons]
    shapes.sort(key=lambda s: -s["area_mm2"])
    result.update(shapes=shapes, area_mm2=round(sum(s["area_mm2"] for s in shapes), 1),
                  open_paths=sum(1 for e in planar.entities if not e.closed))
    if shapes:
        result["equivalent_diameter_mm"] = round(float(np.sqrt(4 * shapes[0]["area_mm2"] / np.pi)), 1)
    return result


def to_glb(scan: Scan) -> bytes:
    """The scan in Duct Studio space as a GLB for the browser (metres inside the file, as glTF wants).

    The page scales it back up to millimetres. Building it takes a second or two and the file is big
    (textures), so the last one is kept until a different scan is loaded.
    """
    cached = _cache.get("glb")
    if cached and cached[0] is scan:
        return cached[1]
    exported = trimesh.Scene()
    for index, mesh in enumerate(scan.meshes):
        copy = mesh.copy()
        copy.apply_scale(0.001)
        exported.add_geometry(copy, geom_name=f"scan_{index}")
    data = exported.export(file_type="glb")
    _cache["glb"] = (scan, data)
    return data


def version(scan: Scan) -> str:
    """A short id that changes when the scan file or scan.yaml changes (used as the browser cache tag)."""
    return hashlib.sha1(repr((str(scan.path), scan.path.stat().st_mtime_ns, scan.config)).encode()).hexdigest()[:16]


def info(scan: Scan | None) -> dict:
    if scan is None:
        return {"available": False}
    return {"available": True, "name": scan.name, "file": scan.path.name, "bounds_mm": scan.bounds_mm,
            "triangles": scan.triangles, "units": scan.config["units"], "up": scan.config["up"],
            "offset_mm": scan.config["offset_mm"], "version": version(scan)}
