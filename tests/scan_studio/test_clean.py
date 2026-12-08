"""Scan cleaning: debris, welding, hole filling, smoothing, and the file / scan.yaml round trip."""
import numpy as np
import pytest
import trimesh

from scan_studio.clean import (clean_meshes, clean_scan_file, fill_small_holes, remove_debris, smooth,
                               weld_vertices)
from scan_studio.scan import ScanError, load_scan_config
from tests.scan_studio.conftest import write_scan

BOX = (2.0, 0.5, 0.3)


def box() -> trimesh.Trimesh:
    return trimesh.Trimesh(*(lambda b: (b.vertices, b.faces))(trimesh.creation.box(extents=BOX)), process=False)


def open_edges(mesh) -> int:
    directed = np.concatenate([mesh.faces[:, [0, 1]], mesh.faces[:, [1, 2]], mesh.faces[:, [2, 0]]])
    existing = {tuple(edge) for edge in directed}
    return sum((b, a) not in existing for a, b in directed)


def pieces(mesh) -> int:
    return len(trimesh.graph.connected_components(mesh.face_adjacency, nodes=np.arange(len(mesh.faces))))


def test_weld_joins_two_halves_that_nearly_touch():
    left, right = box(), box()
    right.apply_translation([0.0, 0.0, 0.0])
    cut = trimesh.Trimesh(np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0.0005]]), [[0, 1, 2], [1, 3, 2]], process=False)
    other = trimesh.Trimesh(np.array([[1, 0, 0.0004], [2, 0, 0], [1, 1, 0], [2, 1, 0]]), [[0, 1, 2], [1, 3, 2]], process=False)
    merged = trimesh.util.concatenate([cut, other])
    assert pieces(merged) == 2
    welded = weld_vertices(merged, 0.001)             # 1 mm in metres
    assert pieces(welded) == 1 and len(welded.vertices) == 6


def test_weld_drops_collapsed_and_repeated_triangles():
    vertices = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 0.0001]])
    faces = [[0, 1, 2], [3, 1, 2], [0, 3, 1]]         # the second repeats the first once welded, the third collapses
    welded = weld_vertices(trimesh.Trimesh(vertices, faces, process=False), 0.001)
    assert len(welded.faces) == 1


def test_debris_below_the_fraction_is_removed_and_the_main_piece_kept():
    speck = trimesh.creation.box(extents=(0.01, 0.01, 0.01))
    speck.apply_translation([5, 5, 5])
    both = trimesh.util.concatenate([box(), speck])
    cleaned = remove_debris(both, 0.01)
    assert pieces(cleaned) == 1 and len(cleaned.faces) == len(box().faces)
    assert pieces(remove_debris(both, 0.0)) == 2     # a zero fraction keeps everything


def punch(mesh, face_indices):
    return trimesh.Trimesh(mesh.vertices, np.delete(mesh.faces, face_indices, axis=0), process=False)


def punch_around_vertex(mesh, vertex=0):
    """Remove every triangle touching one vertex: one clean hole (6 edges on an icosphere)."""
    return punch(mesh, np.flatnonzero((mesh.faces == vertex).any(axis=1)))


def test_a_small_hole_is_filled_and_the_filled_mesh_is_closed():
    sphere = trimesh.creation.icosphere(subdivisions=2)
    holed = punch_around_vertex(sphere)
    assert open_edges(holed) > 0
    filled, count = fill_small_holes(holed, max_edges=24)
    assert count == 1 and open_edges(filled) == 0
    assert filled.is_watertight and filled.is_winding_consistent


def test_a_hole_bigger_than_the_limit_is_left_open():
    sphere = trimesh.creation.icosphere(subdivisions=2)
    holed = punch_around_vertex(sphere)
    boundary = open_edges(holed)
    filled, count = fill_small_holes(holed, max_edges=boundary - 1)
    assert count == 0 and open_edges(filled) == boundary


def test_a_mesh_without_holes_is_returned_as_it_is():
    mesh = trimesh.creation.icosphere(subdivisions=1)
    filled, count = fill_small_holes(mesh, 24)
    assert count == 0 and filled is mesh


def test_smoothing_calms_noise_without_shrinking_the_shape():
    sphere = trimesh.creation.icosphere(subdivisions=3, radius=1.0)
    rng = np.random.default_rng(1)
    noisy = trimesh.Trimesh(sphere.vertices + rng.normal(0, 0.02, sphere.vertices.shape), sphere.faces, process=False)
    smoothed = smooth(noisy, 10)
    spread = lambda m: np.linalg.norm(m.vertices, axis=1).std()
    assert spread(smoothed) < 0.5 * spread(noisy)
    assert np.linalg.norm(smoothed.vertices, axis=1).mean() == pytest.approx(1.0, abs=0.02)
    assert smooth(noisy, 0) is noisy


def test_clean_meshes_reports_every_step():
    speck = trimesh.creation.box(extents=(0.01, 0.01, 0.01))
    speck.apply_translation([5, 5, 5])
    cleaned, report = clean_meshes([punch(box(), [0]), speck], unit_mm=1000.0)
    assert report["before"]["pieces"] == 2 and report["after_debris"]["pieces"] == 1
    assert report["holes_filled"] == 1 and report["after"]["open_edges"] == 0
    assert pieces(cleaned) == 1


def test_clean_meshes_needs_a_mesh():
    with pytest.raises(ScanError, match="no meshes"):
        clean_meshes([], unit_mm=1000.0)


def test_clean_scan_file_writes_a_new_file_and_leaves_the_original(tmp_path):
    folder = write_scan(tmp_path / "scan", "file: duct.glb\n")
    original = (folder / "duct.glb").read_bytes()
    target, report = clean_scan_file(folder)
    assert target.name == "duct_clean.glb" and target.exists()
    assert (folder / "duct.glb").read_bytes() == original
    assert load_scan_config(folder)["file"] == "duct.glb"           # scan.yaml untouched without `use`
    assert report["after"]["open_edges"] == 0


def test_clean_scan_file_with_use_points_scan_yaml_at_the_clean_file(tmp_path):
    folder = write_scan(tmp_path / "scan", "file: duct.glb\nwall_mm: 7\n")
    clean_scan_file(folder, use=True)
    config = load_scan_config(folder)
    assert config["file"] == "duct_clean.glb" and config["wall_mm"] == 7.0
    target, _ = clean_scan_file(folder)                              # cleaning the clean file again keeps one name
    assert target.name == "duct_clean.glb"


def test_clean_scan_file_without_a_scan_says_so(tmp_path):
    with pytest.raises(ScanError, match="no scan file"):
        clean_scan_file(tmp_path)
