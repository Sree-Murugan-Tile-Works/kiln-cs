"""Point clouds from the scan: sample points on its surface and write them as PLY, LAS, PTS or XYZ.

Adapted from `scarn_process/mesh2pcd_gui.py` (without the Qt window). The points are on the scan's surface
(area-weighted, so the density is even), in the units of the meshes given (Duct Studio millimetres).
"""
from __future__ import annotations

import struct
from pathlib import Path

import numpy as np
import trimesh

CLOUD_FORMATS = ("ply", "las", "pts", "xyz")
MAX_POINTS = 2_000_000
LAS_SCALE = 0.001            # LAS stores integers; 0.001 of a millimetre is far finer than any scan
LAS_HEADER_SIZE = 227        # LAS 1.2


def sample_points(meshes: list, count: int, seed: int = 0, use_color: bool = True):
    """Area-weighted random points on the surface of all `meshes`.

    Returns (points Nx3 float, normals Nx3 float, colors Nx3 uint8 or None). Colours come from the mesh
    textures when every mesh has them; otherwise `colors` is None.
    """
    if not 1 <= count <= MAX_POINTS:
        raise ValueError(f"count must be between 1 and {MAX_POINTS}")
    areas = np.array([m.area for m in meshes])
    if not areas.sum() > 0:
        raise ValueError("the meshes have no surface area")
    counts = np.round(count * areas / areas.sum()).astype(int)
    points, normals, colors = [], [], []
    for index, (mesh, n) in enumerate(zip(meshes, counts)):
        if n < 1:
            continue
        rgb = None
        if use_color:
            try:
                p, f, rgb = _sample_with_color(mesh, int(n), seed + index)
            except (ValueError, AttributeError, IndexError):   # no texture or UVs on this mesh
                use_color = False                               # one bare mesh: no colours for the whole cloud
        if rgb is None:
            p, f = trimesh.sample.sample_surface(mesh, int(n), seed=seed + index)
        points.append(p)
        normals.append(mesh.face_normals[f])
        colors.append(rgb)
    rgb_all = np.vstack(colors).astype(np.uint8) if use_color else None
    return np.vstack(points), np.vstack(normals), rgb_all


def _sample_with_color(mesh: trimesh.Trimesh, n: int, seed: int):
    material = getattr(mesh.visual, "material", None)
    if material is not None and hasattr(material, "to_simple"):   # glTF PBR material -> plain texture
        mesh = mesh.copy()
        mesh.visual.material = material.to_simple()
    points, faces, rgba = trimesh.sample.sample_surface(mesh, n, seed=seed, sample_color=True)
    return points, faces, np.asarray(rgba)[:, :3]


def to_ply_bytes(points: np.ndarray, colors: np.ndarray | None = None) -> bytes:
    """Binary little-endian PLY (with RGB when colours are given)."""
    return trimesh.PointCloud(points, colors=colors).export(file_type="ply")


def to_las_bytes(points: np.ndarray, colors: np.ndarray | None = None) -> bytes:
    """LAS 1.2: point format 2 (XYZ + RGB) with colours, format 0 (XYZ) without."""
    points = np.asarray(points, dtype=np.float64)
    low, high = points.min(0), points.max(0)
    record_format, record_length = (2, 26) if colors is not None else (0, 20)
    dtype = [("xyz", "<i4", 3), ("intensity", "<u2"), ("flags", "u1"), ("classification", "u1"),
             ("scan_angle", "i1"), ("user_data", "u1"), ("source_id", "<u2")]
    if colors is not None:
        dtype.append(("rgb", "<u2", 3))
    records = np.zeros(len(points), dtype=dtype)
    assert records.dtype.itemsize == record_length
    records["xyz"] = np.round((points - low) / LAS_SCALE).astype("<i4")
    records["flags"] = 0b00001001   # return 1 of 1
    if colors is not None:
        records["rgb"] = np.asarray(colors, dtype=np.uint16)[:, :3] * 257   # 8-bit to 16-bit
    header = struct.pack(
        "<4sHHIHH8sBB32s32sHHHIIBHI5I3d3d6d",
        b"LASF", 0, 0, 0, 0, 0, b"\0" * 8, 1, 2,
        b"duct_studio".ljust(32, b"\0"), b"scan".ljust(32, b"\0"),
        1, 2026, LAS_HEADER_SIZE, LAS_HEADER_SIZE, 0, record_format, record_length,
        len(points), len(points), 0, 0, 0, 0,
        LAS_SCALE, LAS_SCALE, LAS_SCALE, low[0], low[1], low[2],
        high[0], low[0], high[1], low[1], high[2], low[2])
    assert len(header) == LAS_HEADER_SIZE
    return header + records.tobytes()


def to_pts_bytes(points: np.ndarray, colors: np.ndarray | None = None) -> bytes:
    """PTS (ReCap / AutoCAD): a count line, then `x y z intensity r g b`."""
    n = len(points)
    rgb = colors if colors is not None else np.full((n, 3), 200, np.uint8)
    data = np.hstack([points, np.zeros((n, 1)), rgb.astype(float)])
    lines = [str(n)] + [f"{x:.4f} {y:.4f} {z:.4f} {int(i)} {int(r)} {int(g)} {int(b)}" for x, y, z, i, r, g, b in data]
    return ("\n".join(lines) + "\n").encode("ascii")


def to_xyz_bytes(points: np.ndarray, colors: np.ndarray | None = None) -> bytes:
    """Plain text: `x y z` (and `r g b`) per line."""
    data = np.hstack([points] + ([colors.astype(float)] if colors is not None else []))
    return ("\n".join(" ".join(f"{v:.4f}" for v in row) for row in data) + "\n").encode("ascii")


_WRITERS = {"ply": to_ply_bytes, "las": to_las_bytes, "pts": to_pts_bytes, "xyz": to_xyz_bytes}


def cloud_bytes(fmt: str, points: np.ndarray, colors: np.ndarray | None = None) -> bytes:
    if fmt not in _WRITERS:
        raise ValueError(f"format must be one of {CLOUD_FORMATS}, not {fmt!r}")
    return _WRITERS[fmt](points, colors)


def save_cloud(path: Path | str, points: np.ndarray, colors: np.ndarray | None = None) -> None:
    """Write a cloud to `path`; the format comes from the file extension."""
    path = Path(path)
    path.write_bytes(cloud_bytes(path.suffix.lower().lstrip("."), points, colors))
