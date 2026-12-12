"""Step 3b: the closed inside surface of the tunnel and its tap helpers (no OpenFOAM needed)."""
import math

import numpy as np
import pytest
import trimesh
from shapely.geometry import LinearRing, Point

from cfd import geometry
from scan_studio.tunnel import load_spec
from tools import nozzle_analysis as na

# Taps in the scan frame that land in the contraction (P1) and the throat (P2), as the real ones do.
SPEC = load_spec()
TAPS = {"p1": [-111.4, SPEC["start_scan_y"] + 3177.1, -3.2], "p2": [101.9, SPEC["start_scan_y"] + 3676.4, -225.1]}


@pytest.fixture(scope="module")
def domain():
    return geometry.build_domain(SPEC, 690.0)


def test_domain_is_a_closed_consistent_solid(domain):
    mesh = trimesh.Trimesh(domain.vertices, domain.faces, process=False)
    assert mesh.is_watertight and mesh.is_winding_consistent
    assert mesh.volume > 0                       # normals point out of the fluid


def test_volume_matches_the_integral_of_the_cross_section_area(domain):
    spec = geometry.spec_with_throat(SPEC, 690.0)
    us = np.array(domain.stations_mm)
    areas = [geometry.inner_polygon(spec, u).area * geometry.MM ** 2 for u in us]
    expected = np.trapezoid(areas, us * geometry.MM)
    mesh = trimesh.Trimesh(domain.vertices, domain.faces, process=False)
    assert mesh.volume == pytest.approx(expected, rel=2e-3)


def test_inlet_and_outlet_are_the_inside_of_the_square(domain):
    side = (SPEC["size"] - 2 * SPEC["wall"]) * geometry.MM
    assert domain.inlet_area_m2 == pytest.approx(side ** 2, rel=1e-6)
    assert domain.outlet_area_m2 == pytest.approx(side ** 2, rel=1e-6)


def test_every_triangle_has_a_known_patch_and_the_caps_are_flat(domain):
    assert set(domain.face_patch) == set(geometry.PATCHES)
    assert len(domain.face_patch) == len(domain.faces)
    inlet_y = domain.vertices[domain.patch_faces("inlet")][:, :, 1]
    outlet_y = domain.vertices[domain.patch_faces("outlet")][:, :, 1]
    assert np.allclose(inlet_y, 0.0)
    assert np.allclose(outlet_y, SPEC["length"] * geometry.MM)


def test_throat_is_the_given_inside_diameter():
    spec = geometry.spec_with_throat(SPEC, 690.0)
    assert geometry.inner_polygon(spec, 3700.0).area * geometry.MM ** 2 == pytest.approx(math.pi / 4 * 0.690 ** 2, rel=2e-3)
    assert geometry.spec_with_throat(SPEC, 600.0) is not SPEC
    assert any(s.get("diameter") == na.YAML_THROAT_DIAMETER_MM for s in SPEC["sections"])     # the original is untouched


def test_stations_are_sorted_include_both_ends_and_are_not_far_apart():
    us = geometry.stations_mm(SPEC)
    assert us[0] == 0.0 and us[-1] == SPEC["length"]
    assert all(b > a for a, b in zip(us, us[1:]))
    assert max(b - a for a, b in zip(us, us[1:])) <= geometry.MAX_STATION_GAP_MM + 1e-9


def test_inner_ring_lies_on_the_flow_boundary_and_keeps_the_square_corners():
    ring = geometry.inner_ring(SPEC, 100.0)
    boundary = LinearRing(geometry.inner_polygon(SPEC, 100.0).exterior.coords)
    assert all(boundary.distance(Point(p)) < 1e-6 for p in ring)
    assert np.abs(ring).max() == pytest.approx(525.0, abs=1e-6)          # inside half-width 1050 / 2
    assert np.linalg.norm(ring, axis=1).max() == pytest.approx(525.0 * math.sqrt(2), rel=1e-6)    # a corner is a ring point


def test_tap_points_move_into_the_tunnel_frame_in_metres():
    points = geometry.tap_points_m(SPEC, TAPS)
    assert points["p1"][1] == pytest.approx(3.1771)
    assert points["p2"][1] == pytest.approx(3.6764)
    assert points["p1"][0] == pytest.approx((-111.4 - SPEC["axis_scan_xz"][0]) * 1e-3)


def test_ring_wall_points_are_on_the_wall_all_round():
    spec = geometry.spec_with_throat(SPEC, 690.0)
    points = geometry.ring_wall_points_m(spec, 3676.4)
    assert len(points) == geometry.RING_PROBE_COUNT
    boundary = LinearRing(geometry.inner_polygon(spec, 3676.4).exterior.coords)
    assert all(boundary.distance(Point(p[0] / geometry.MM, p[2] / geometry.MM)) < 1e-6 for p in points)
    assert all(p[1] == pytest.approx(3.6764) for p in points)


def test_tap_areas_match_the_analysis_script():
    areas = geometry.tap_areas_m2(SPEC, TAPS, 690.0)
    assert areas["a2_m2"] == pytest.approx(math.pi / 4 * 0.690 ** 2, rel=2e-3)
    assert areas["a1_m2"] == pytest.approx(0.8907, rel=1e-3)
    assert areas["u1_mm"] == pytest.approx(3177.1) and areas["u2_mm"] == pytest.approx(3676.4)


def test_stl_has_one_solid_per_patch_and_one_facet_per_triangle(tmp_path, domain):
    path = tmp_path / "tunnel.stl"
    geometry.write_stl(path, domain)
    text = path.read_text(encoding="ascii")
    for patch in geometry.PATCHES:
        assert f"solid {patch}\n" in text and f"endsolid {patch}\n" in text
    assert text.count("facet normal") == len(domain.faces)


def test_obstacles_are_added_to_the_walls_solid(tmp_path, domain):
    obstacles = geometry.obstacle_meshes(geometry.spec_with_throat(SPEC, 690.0))
    assert obstacles and all(corners.max() < 10 for corners, _ in obstacles)        # metres, not millimetres
    plain, with_plates = tmp_path / "a.stl", tmp_path / "b.stl"
    geometry.write_stl(plain, domain)
    geometry.write_stl(with_plates, domain, obstacles)
    extra = sum(len(faces) for _, faces in obstacles)
    assert with_plates.read_text().count("facet normal") == plain.read_text().count("facet normal") + extra


def test_wall_line_follows_the_tap_azimuth_along_the_wall():
    spec = geometry.spec_with_throat(SPEC, 690.0)
    tap = geometry.tap_points_m(SPEC, TAPS)["p2"]
    us = [3500.0, 3700.0, 3800.0]
    points = geometry.wall_line_points_m(spec, (tap[0], tap[2]), us)
    assert [round(p[1], 6) for p in points] == [3.5, 3.7, 3.8]
    angle = math.atan2(tap[2], tap[0])
    for (x, _, z), u in zip(points, us):
        assert math.atan2(z, x) == pytest.approx(angle, abs=1e-9)                                   # on the tap's ray
        boundary = LinearRing(geometry.inner_polygon(spec, u).exterior.coords)
        assert boundary.distance(Point(x / geometry.MM, z / geometry.MM)) < 1e-6                    # and on the wall


def test_line_areas_follow_the_contraction():
    spec = geometry.spec_with_throat(SPEC, 690.0)
    areas = geometry.line_areas_m2(spec, [100.0, 3300.0, 3700.0])
    assert areas[0] > areas[1] > areas[2]
    assert areas[2] == pytest.approx(math.pi / 4 * 0.69 ** 2, rel=2e-3)
