"""Clean the Poly scan: remove debris, weld the pieces, fill small holes, smooth lightly.

    python -m scan_studio.clean                 # writes scan/<name>_clean.glb, the original stays untouched
    python -m scan_studio.clean --use           # ... and points scan.yaml at the cleaned file

Steps, in this order (plan: `project/duct-studio-scan-plan.md`, "Cleaning the scan"):

1. Merge the meshes into one and weld vertices closer than `weld_mm`, so touching pieces connect.
2. Drop loose pieces smaller than `debris_fraction` of the largest piece (floating scan noise).
3. Fill holes whose outline has at most `max_hole_edges` edges (a fan of triangles to the hole's centre). Big gaps are
   areas the scan never saw: they are left open, not invented.
4. Taubin smoothing, `smooth_iterations` times. Unlike plain Laplacian smoothing it does not shrink the duct.

The mesh stays in the file's own units and axes (only geometry is written: the texture is dropped), so `units` and
`up` in `scan.yaml` still apply to the cleaned file. Pure geometry; nothing here touches hardware.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import trimesh
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

from .scan import (ScanError, UNIT_TO_MM, _find_mesh_file, load_scan_config, save_scan_config)

DEFAULT_WELD_MM = 1.0           # vertices closer than this are the same vertex (the mesh edges are about 25 mm)
DEFAULT_DEBRIS_FRACTION = 0.01  # loose pieces below this share of the largest piece's area are removed
DEFAULT_MAX_HOLE_EDGES = 24     # about 0.6 m of outline at the scan's edge length
DEFAULT_SMOOTH_ITERATIONS = 5   # light: more rounds the constriction near the orifice plate
TAUBIN_LAMBDA = 0.5             # Taubin pair: shrink step ...
TAUBIN_NU = 0.5128              # ... and the slightly larger inflate step (trimesh takes it positive) that cancels the
                                # shrink; trimesh asks for 0 < 1/lambda - 1/nu < 0.1, here 0.05
CLEAN_SUFFIX = "_clean"


def merge_meshes(meshes: list) -> trimesh.Trimesh:
    """All meshes as one plain mesh (no texture, no vertex merging yet)."""
    plain = [trimesh.Trimesh(m.vertices, m.faces, process=False) for m in meshes]
    return trimesh.util.concatenate(plain)


def weld_vertices(mesh: trimesh.Trimesh, tolerance: float) -> trimesh.Trimesh:
    """Vertices closer than `tolerance` become one; triangles that collapse or repeat are dropped."""
    vertices = np.asarray(mesh.vertices)
    pairs = cKDTree(vertices).query_pairs(tolerance, output_type="ndarray")
    count = len(vertices)
    graph = coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(count, count))
    groups, label = connected_components(graph, directed=False)
    centres = np.zeros((groups, 3))
    np.add.at(centres, label, vertices)
    centres /= np.bincount(label, minlength=groups)[:, None]
    faces = label[np.asarray(mesh.faces)]
    keep = (faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])
    faces = faces[keep]
    _, first = np.unique(np.sort(faces, axis=1), axis=0, return_index=True)    # a triangle listed twice stays once
    welded = trimesh.Trimesh(centres, faces[np.sort(first)], process=False)
    welded.remove_unreferenced_vertices()
    return welded


def remove_debris(mesh: trimesh.Trimesh, fraction: float) -> trimesh.Trimesh:
    """Drop the connected pieces whose area is below `fraction` of the largest piece's area."""
    if not len(mesh.faces):
        return mesh
    pieces = trimesh.graph.connected_components(mesh.face_adjacency, nodes=np.arange(len(mesh.faces)))
    areas = np.array([mesh.area_faces[piece].sum() for piece in pieces])
    keep = [piece for piece, area in zip(pieces, areas) if area >= fraction * areas.max()]
    cleaned = trimesh.Trimesh(mesh.vertices, mesh.faces[np.concatenate(keep)], process=False)
    cleaned.remove_unreferenced_vertices()
    return cleaned


def _boundary_loops(mesh: trimesh.Trimesh) -> list[list[int]]:
    """Closed outlines of the open boundary, each as a vertex list in the winding direction of the faces next to it.
    An outline that touches itself or another outline (a vertex with two ways on) is skipped: no safe way to fill it."""
    faces = np.asarray(mesh.faces)
    directed = np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    existing = {tuple(edge) for edge in directed}
    boundary = [(a, b) for a, b in directed if (b, a) not in existing]
    starts: dict[int, list[int]] = {}
    for a, b in boundary:
        starts.setdefault(int(a), []).append(int(b))
    loops, seen = [], set()
    for a, b in boundary:
        a, b = int(a), int(b)
        if (a, b) in seen:
            continue
        loop, current, closed = [a], (a, b), False
        while True:
            seen.add(current)
            nxt = starts.get(current[1], [])
            if len(nxt) != 1:
                break
            if nxt[0] == a:
                closed = True
                break
            if (current[1], nxt[0]) in seen:
                break
            loop.append(current[1])
            current = (current[1], nxt[0])
        if closed:
            loop.append(current[1])
            loops.append(loop)
    return loops


def fill_small_holes(mesh: trimesh.Trimesh, max_edges: int) -> tuple[trimesh.Trimesh, int]:
    """Close every hole outlined by at most `max_edges` edges with a fan of triangles to its centre.
    Returns the mesh and the number of holes filled."""
    vertices, new_faces, filled = [np.asarray(mesh.vertices)], [], 0
    next_index = len(mesh.vertices)
    for loop in _boundary_loops(mesh):
        if len(loop) > max_edges:
            continue
        centre = np.asarray(mesh.vertices)[loop].mean(axis=0)
        vertices.append(centre[None, :])
        for a, b in zip(loop, loop[1:] + loop[:1]):
            new_faces.append((b, a, next_index))      # the face edge was a->b, so the new face runs b->a
        next_index += 1
        filled += 1
    if not filled:
        return mesh, 0
    faces = np.vstack([np.asarray(mesh.faces), np.array(new_faces)])
    return trimesh.Trimesh(np.vstack(vertices), faces, process=False), filled


def smooth(mesh: trimesh.Trimesh, iterations: int) -> trimesh.Trimesh:
    """A copy with `iterations` rounds of Taubin smoothing (a shrink step then an inflate step, so no net shrinking);
    0 returns the mesh unchanged."""
    if iterations <= 0:
        return mesh
    smoothed = trimesh.Trimesh(mesh.vertices.copy(), mesh.faces.copy(), process=False)
    trimesh.smoothing.filter_taubin(smoothed, lamb=TAUBIN_LAMBDA, nu=TAUBIN_NU, iterations=2 * iterations)
    return smoothed


def _stats(mesh: trimesh.Trimesh) -> dict:
    pieces = (len(trimesh.graph.connected_components(mesh.face_adjacency, nodes=np.arange(len(mesh.faces))))
              if len(mesh.faces) else 0)
    directed = np.concatenate([mesh.faces[:, [0, 1]], mesh.faces[:, [1, 2]], mesh.faces[:, [2, 0]]])
    existing = {tuple(edge) for edge in directed}
    open_edges = sum((b, a) not in existing for a, b in directed)
    return {"triangles": int(len(mesh.faces)), "pieces": int(pieces), "open_edges": int(open_edges)}


def clean_meshes(meshes: list, unit_mm: float, weld_mm: float = DEFAULT_WELD_MM,
                 debris_fraction: float = DEFAULT_DEBRIS_FRACTION, max_hole_edges: int = DEFAULT_MAX_HOLE_EDGES,
                 smooth_iterations: int = DEFAULT_SMOOTH_ITERATIONS) -> tuple[trimesh.Trimesh, dict]:
    """The cleaned mesh and a report of what each step did. `unit_mm` is how many mm one file unit is (m: 1000)."""
    if not meshes:
        raise ScanError("nothing to clean: no meshes")
    merged = merge_meshes(meshes)
    report = {"before": _stats(merged)}
    welded = weld_vertices(merged, weld_mm / unit_mm)
    report["welded"] = _stats(welded)
    swept = remove_debris(welded, debris_fraction)
    report["after_debris"] = _stats(swept)
    filled, holes = fill_small_holes(swept, max_hole_edges)
    report["holes_filled"] = holes
    result = smooth(filled, smooth_iterations)
    report["after"] = _stats(result)
    return result, report


def clean_scan_file(scan_dir: Path | str, use: bool = False, **options) -> tuple[Path, dict]:
    """Clean the scan file named in `scan.yaml` and write `<name>_clean.glb` beside it (the original stays).
    With `use`, `scan.yaml` is pointed at the cleaned file."""
    scan_dir = Path(scan_dir)
    config = load_scan_config(scan_dir)
    source = _find_mesh_file(scan_dir, config)
    if source is None:
        raise ScanError(f"no scan file in {scan_dir}")
    try:
        loaded = trimesh.load(str(source), force="scene")
    except Exception as exc:       # trimesh raises many kinds of errors for unreadable files
        raise ScanError(f"cannot read {source.name}: {exc}") from exc
    meshes = [g for g in loaded.dump() if isinstance(g, trimesh.Trimesh) and len(g.faces)]
    cleaned, report = clean_meshes(meshes, UNIT_TO_MM[config["units"]], **options)
    stem = source.stem[: -len(CLEAN_SUFFIX)] if source.stem.endswith(CLEAN_SUFFIX) else source.stem
    target = scan_dir / f"{stem}{CLEAN_SUFFIX}.glb"
    target.write_bytes(cleaned.export(file_type="glb"))
    if use:
        save_scan_config(scan_dir, {**config, "file": target.name})
    return target, report


def format_report(report: dict) -> str:
    rows = [("as scanned", "before"), ("welded", "welded"), ("debris removed", "after_debris"), ("cleaned", "after")]
    lines = [f"{label:16} {report[key]['triangles']:>8} triangles {report[key]['pieces']:>5} pieces "
             f"{report[key]['open_edges']:>6} open edges" for label, key in rows]
    return "\n".join(lines + [f"holes filled: {report['holes_filled']}"])


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scan-dir", default=Path(__file__).parent / "scan", type=Path)
    parser.add_argument("--use", action="store_true", help="point scan.yaml at the cleaned file")
    parser.add_argument("--weld-mm", type=float, default=DEFAULT_WELD_MM)
    parser.add_argument("--debris", type=float, default=DEFAULT_DEBRIS_FRACTION, help="fraction of the largest piece")
    parser.add_argument("--max-hole-edges", type=int, default=DEFAULT_MAX_HOLE_EDGES)
    parser.add_argument("--smooth", type=int, default=DEFAULT_SMOOTH_ITERATIONS, help="Taubin iterations, 0 = none")
    args = parser.parse_args(argv)
    target, report = clean_scan_file(args.scan_dir, use=args.use, weld_mm=args.weld_mm, debris_fraction=args.debris,
                                     max_hole_edges=args.max_hole_edges, smooth_iterations=args.smooth)
    print(format_report(report))
    print(f"written: {target}" + ("  (scan.yaml now uses it)" if args.use else ""))


if __name__ == "__main__":
    main()
