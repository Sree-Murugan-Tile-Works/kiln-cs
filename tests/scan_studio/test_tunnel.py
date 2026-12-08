"""The clean tunnel: the yaml rules, the geometry it builds, and the routes. Uses a small made-up tunnel, plus one check
that the real `model/tunnel.yaml` builds."""
import copy
import json

import numpy as np
import pytest

from scan_studio.scan import ScanError
from scan_studio.server import create_app
from scan_studio.tunnel import RING_POINTS, build_tunnel, check_spec, load_spec, section_points, tunnel_mesh, wall_of
from tests.scan_studio.conftest import write_scan

SIZE, WALL = 400.0, 5.0
RAW = {
    "start_scan_y": -500, "axis_scan_xz": [10, -30], "length": 3000, "wall": WALL, "size": SIZE,
    "sections": [{"u": 0, "shape": "square"}, {"u": 1000, "shape": "square"},
                 {"u": 1300, "shape": "circle", "diameter": 380},
                 {"u": 1500, "shape": "circle", "diameter": 200, "centre": [10, -6]},
                 {"u": 1700, "shape": "circle", "diameter": 200, "centre": [10, -6]},
                 {"u": 1800, "shape": "square"}, {"u": 3000, "shape": "square"}],
    "slot": {"u_from": 300, "length": 100, "walls": ["top", "bottom", "-x"]},
    "strips": {"first_u": 100, "length": 80, "width": 120, "gap": 40, "count": 2},
    "access": {"wall": "top", "u_centre": 2400, "along": 300, "across": 200},
}


def spec(**change):
    raw = copy.deepcopy(RAW)
    raw.update(change)
    return check_spec(raw)


@pytest.fixture(scope="module")
def model():
    return build_tunnel(spec())


def triangles(model):
    pos = np.array(model["positions"]).reshape(-1, 3)
    return pos[np.array(model["indices"]).reshape(-1, 3)]          # (n, 3 corners, 3 coordinates)


# ---------------------------------------------------------------- the yaml rules

@pytest.mark.parametrize("change, message", [
    ({"length": -5}, "length"),
    ({"wall": 300}, "no opening"),
    ({"sections": RAW["sections"][:1]}, "at least two"),
    ({"sections": [{"u": 10, "shape": "square"}, {"u": 3000, "shape": "square"}]}, "rise from 0"),
    ({"sections": [{"u": 0, "shape": "square"}, {"u": 2000, "shape": "square"}]}, "rise from 0"),
    ({"sections": [{"u": 0, "shape": "hexagon"}, {"u": 3000, "shape": "square"}]}, "square or circle"),
    ({"sections": [{"u": 0, "shape": "circle", "diameter": 500}, {"u": 3000, "shape": "square"}]}, "does not fit"),
    ({"sections": [{"u": 0, "shape": "circle", "diameter": 380, "centre": [50, 0]}, {"u": 3000, "shape": "square"}]}, "does not fit"),
    ({"slot": {"u_from": 1100, "length": 100, "walls": ["top"]}}, "straight square"),
    ({"slot": {"u_from": 300, "length": 100, "walls": ["floor"]}}, "walls"),
    ({"access": {"wall": "top", "u_centre": 2400, "along": 300, "across": 399}}, "wider than the wall"),
    ({"access": {"wall": "left", "u_centre": 2400, "along": 300, "across": 100}}, "needs wall"),
    ({"access": {"wall": "top", "u_centre": 350, "along": 100, "across": 100}}, "overlap"),
    ({"strips": {"first_u": 900, "length": 80, "width": 120, "gap": 40, "count": 2}}, "straight square"),
    ({"strips": {"first_u": 100, "length": 80, "width": 400, "gap": 40, "count": 2}}, "more than half the inside"),
    ({"size": "big"}, "size"),
])
def test_bad_yaml_is_refused_with_the_key_at_fault(change, message):
    with pytest.raises(ScanError, match=message):
        spec(**change)


CIRCLE = {"wall": "top", "shape": "circle", "u_centre": 2400, "across_centre": 30, "diameter": 160}


@pytest.mark.parametrize("access, message", [
    ({**CIRCLE, "diameter": 390}, "does not fit"),
    ({**CIRCLE, "across_centre": 120}, "does not fit"),
    ({k: v for k, v in CIRCLE.items() if k != "diameter"}, "diameter"),
    ({**CIRCLE, "shape": "star"}, "shape"),
    ({**CIRCLE, "u_centre": 1200}, "straight square"),
])
def test_bad_circular_access_is_refused(access, message):
    with pytest.raises(ScanError, match=message):
        spec(access=access)


def test_a_circular_access_hole_is_cut_round_and_in_the_right_place():
    built = build_tunnel(spec(access=CIRCLE))
    tri = triangles(built)
    centre = tri.mean(axis=1)
    top = np.array([wall_of(x, z) == "top" for x, z in centre[:, [0, 2]]])
    distance = np.hypot(centre[:, 0] - 30, centre[:, 1] - 2400)
    assert not np.any(top & (distance < 70))                       # nothing left well inside the hole
    assert np.any(top & (distance > 100) & (distance < 140))      # the plate is there just outside it
    realised = built["realised"]["access"]
    assert realised["along_mm"] == pytest.approx(160, abs=20) and realised["across_mm"] == pytest.approx(160, abs=20)
    assert built["realised"]["access"]["u_from"] == 2320 and built["realised"]["access"]["u_to"] == 2480


def test_a_circular_hole_gets_rings_through_it_so_its_edge_is_smooth():
    built = build_tunnel(spec(access=CIRCLE))
    inside = [u for u in built["stations_mm"] if 2320 <= u <= 2480]
    assert len(inside) >= 10 and max(np.diff(inside)) <= 16


def test_the_openings_and_strips_are_optional():
    plain = spec(slot=None, strips=None, access=None)
    built = build_tunnel(plain)
    assert built["strips"]["indices"] == [] and built["realised"] == {}


def test_a_feature_may_sit_in_the_second_square_part():
    assert build_tunnel(spec())["realised"]["access"]["u_from"] == 2250


# ---------------------------------------------------------------- the surface

def test_the_shell_fills_the_size_and_runs_the_length(model):
    pos = np.array(model["positions"]).reshape(-1, 3)
    assert pos[:, 0].min() == -SIZE / 2 and pos[:, 0].max() == SIZE / 2
    assert pos[:, 2].min() == -SIZE / 2 and pos[:, 2].max() == SIZE / 2
    assert pos[:, 1].min() == 0 and pos[:, 1].max() == 3000


def test_a_straight_square_part_lies_on_the_square(model):
    pos = np.array(model["positions"]).reshape(-1, 3)
    straight = pos[pos[:, 1] <= 1000]
    assert np.allclose(np.maximum(np.abs(straight[:, 0]), np.abs(straight[:, 2])), SIZE / 2, atol=0.06)


def test_the_circles_are_circles_at_their_centres(model):
    pos = np.array(model["positions"]).reshape(-1, 3)
    throat = pos[pos[:, 1] == 1600]
    assert throat.size == 0                      # no ring inside a straight stretch: two rings are enough
    at_1500 = pos[pos[:, 1] == 1500]
    radius = np.hypot(at_1500[:, 0] - 10, at_1500[:, 2] + 6)
    assert np.allclose(radius, 100, atol=0.1) and len(at_1500) == RING_POINTS


def test_the_transition_narrows_smoothly(model):
    pos = np.array(model["positions"]).reshape(-1, 3)
    areas = []
    for u in sorted(set(pos[:, 1])):
        if 1000 <= u <= 1300:
            ring = pos[pos[:, 1] == u][:, [0, 2]]
            areas.append(0.5 * abs(np.sum(ring[:, 0] * np.roll(ring[:, 1], -1) - np.roll(ring[:, 0], -1) * ring[:, 1])))
    assert len(areas) >= 8 and np.all(np.diff(areas) < 0)
    assert np.max(np.abs(np.diff(areas))) < 0.25 * (areas[0] - areas[-1])      # no step: spread over many rings


def test_the_shell_faces_outwards(model):
    tri = triangles(model)
    centre = tri.mean(axis=1)
    normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    straight = (centre[:, 1] < 1000) & (np.linalg.norm(normal, axis=1) > 0)
    outward = np.einsum("ij,ij->i", normal[straight][:, [0, 2]], centre[straight][:, [0, 2]])
    assert np.all(outward > 0)


# ---------------------------------------------------------------- openings and strips

def inside_u(model, low, high):
    tri = triangles(model)
    centre = tri.mean(axis=1)
    return tri, centre, (centre[:, 1] > low) & (centre[:, 1] < high)


def test_the_slot_is_cut_in_the_top_bottom_and_minus_x_walls_only(model):
    _, centre, within = inside_u(model, 300, 400)
    walls = {wall_of(x, z) for x, z in centre[within][:, [0, 2]]}
    assert walls == {"+x"}
    assert model["realised"]["slot"] == {"u_from": 300.0, "u_to": 400.0}


def test_the_slot_leaves_the_walls_either_side_of_it(model):
    _, centre, before = inside_u(model, 50, 250)            # the quads run from one ring to the next: 0 to 300, then 400 to 1000
    _, centre_after, after = inside_u(model, 500, 900)
    assert {wall_of(x, z) for x, z in centre[before][:, [0, 2]]} == {"+x", "top", "-x", "bottom"}
    assert {wall_of(x, z) for x, z in centre_after[after][:, [0, 2]]} == {"+x", "top", "-x", "bottom"}


def test_the_access_opening_is_cut_in_the_top_wall_across_its_width(model):
    tri, centre, within = inside_u(model, 2250, 2550)
    top = np.array([wall_of(x, z) == "top" for x, z in centre[:, [0, 2]]])
    cut_zone = within & top
    assert np.all(np.abs(centre[cut_zone][:, 0]) > 100)            # only the edges of the wall remain
    other_walls = within & ~top
    assert other_walls.sum() > 0
    realised = model["realised"]["access"]
    assert realised["u_from"] == 2250 and realised["u_to"] == 2550
    ring_gap = SIZE / RING_POINTS * 4          # the cut snaps to ring points: a few mm at the middle of a wall
    assert abs(realised["across_mm"] - 200) < ring_gap


def test_the_strips_are_one_flat_plate_across_each_corner(model):
    strips = model["strips"]
    pos = np.array(strips["positions"]).reshape(-1, 3)
    assert len(pos) == 2 * 4 * 8 and len(strips["indices"]) == 2 * 4 * 12 * 3      # 2 places x 4 corners x one plate
    inner = SIZE / 2 - WALL
    assert np.abs(pos[:, [0, 2]]).max() == pytest.approx(inner, abs=1e-6)             # nothing pokes through a wall
    assert sorted(set(pos[:, 1])) == [100, 180, 220, 300]


def test_each_plate_is_the_long_side_of_a_45_degree_triangle_with_the_walls(model):
    pos = np.array(model["strips"]["positions"]).reshape(-1, 3)
    one = pos[:8]                                           # the first plate: 8 corners, 4 at each end along the tunnel
    inner, width = SIZE / 2 - WALL, 120.0
    wall_side = one[(one[:, 1] == 100)][:, [0, 2]]
    a, b = wall_side[0], wall_side[2]                       # the two points of the plate's face on the walls
    assert np.linalg.norm(a - b) == pytest.approx(width, abs=0.2)      # coordinates are rounded to 0.1 mm
    legs = width / np.sqrt(2)
    on_walls = sorted([abs(a[0]), abs(a[1]), abs(b[0]), abs(b[1])])
    assert on_walls[-1] == pytest.approx(inner, abs=0.1) and on_walls[-2] == pytest.approx(inner, abs=0.1)           # one end on each wall
    assert on_walls[0] == pytest.approx(inner - legs, abs=0.1)
    # the plate leans at 45 degrees: the vector between the two ends has equal parts across and up
    assert abs(abs(a[0] - b[0]) - abs(a[1] - b[1])) < 0.2


def test_the_real_plates_are_410_wide_and_190_long_at_820_then_1270():
    real = build_tunnel(load_spec())
    pos = np.array(real["strips"]["positions"]).reshape(-1, 3)
    assert sorted(set(pos[:, 1])) == [820, 1010, 1270, 1460, 4240, 4430, 5480, 5670]
    one = pos[:8]
    face = one[one[:, 1] == 820][:, [0, 2]]
    assert np.linalg.norm(face[0] - face[2]) == pytest.approx(410, abs=0.2)


def test_attach_points_describe_both_ends(model):
    assert model["attach"]["start"] == {"point_mm": [0, 0, 0], "normal": [0, -1, 0], "size_mm": SIZE}
    assert model["attach"]["end"]["point_mm"] == [0, 3000, 0] and model["attach"]["end"]["normal"] == [0, 1, 0]
    assert model["frame"]["origin_in_scan_mm"] == [10, -500, -30]


def test_the_model_is_plain_json_and_a_trimesh(model):
    json.dumps(model)
    mesh = tunnel_mesh(model)
    assert len(mesh.faces) == len(model["indices"]) // 3 + len(model["strips"]["indices"]) // 3


def test_section_points_for_a_square_hit_the_corners():
    ring = section_points({"shape": "square", "diameter": None, "centre": [0, 0]}, 100.0)
    assert ring[0] == pytest.approx([50, 0]) and ring[RING_POINTS // 8] == pytest.approx([50, 50])


# ---------------------------------------------------------------- the real data file and the routes

def test_the_real_tunnel_yaml_builds():
    real = build_tunnel(load_spec())
    assert real["size_mm"] == 1060 and real["length_mm"] == 6000 and real["wall_mm"] == 5
    assert real["realised"]["slot"]["u_to"] - real["realised"]["slot"]["u_from"] == 190
    assert real["access"]["shape"] == "circle" and real["access"]["wall"] == "top" and real["slot"]["walls"] == ["top"]
    cover = np.array(real["cover"]["positions"]).reshape(-1, 3)
    assert np.ptp(cover[:, 1]) == pytest.approx(450 + 80, abs=0.5)         # the hole is closed (not cut); the lid is 40 mm wider all round
    assert len(real["strips"]["indices"]) > 0 and len(real["stations_mm"]) > 10


@pytest.fixture
def client(tmp_path):
    folder = write_scan(tmp_path / "scan")
    return create_app(scan_dir=folder, out_dir=tmp_path / "out").test_client()


def test_the_route_serves_the_tunnel(client):
    data = client.get("/api/scan/tunnel.json").get_json()
    assert data["size_mm"] == 1060 and data["attach"]["start"]["normal"] == [0, -1, 0]


def test_a_broken_yaml_gives_a_readable_error(tmp_path):
    bad = tmp_path / "tunnel.yaml"
    bad.write_text("size: 1060\n", encoding="utf-8")
    app = create_app(scan_dir=write_scan(tmp_path / "scan"), out_dir=tmp_path / "out", tunnel_spec=bad)
    response = app.test_client().get("/api/scan/tunnel.json")
    assert response.status_code == 400 and "start_scan_y" in response.get_json()["error"]


def test_the_analysis_route_has_nothing_before_it_is_run(client):
    assert client.get("/api/scan/tunnel/analysis.json").status_code == 404


# ---------------------------------------------------------------- rear plates and the grille

def test_rear_strips_are_placed_by_distance_from_a_reference():
    built = build_tunnel(spec(strips=None, rear_strips={"from_u": 1900, "length": 50, "width": 120, "offsets": [100, 700]}))
    pos = np.array(built["strips"]["positions"]).reshape(-1, 3)
    assert len(pos) == 2 * 4 * 8
    assert sorted(set(pos[:, 1])) == [2000, 2050, 2600, 2650]


def test_rear_strips_must_lie_in_a_straight_square_part():
    with pytest.raises(ScanError, match="rear_strips.*straight square"):
        spec(rear_strips={"from_u": 1000, "length": 50, "width": 120, "offsets": [100]})
    with pytest.raises(ScanError, match="rear_strips.offsets"):
        spec(rear_strips={"from_u": 1900, "length": 50, "width": 120, "offsets": []})


GRILLE = {"cells": 3, "cell": 40, "divider": 5, "height": 380}


def test_the_grille_is_a_grid_of_equal_open_cells_in_the_slot():
    built = build_tunnel(spec(grille=GRILLE))
    pos = np.array(built["grille"]["positions"]).reshape(-1, 3)
    grid = 3 * 40 + 2 * 5
    assert sorted(set(pos[:, 1])) == [300, 400]                              # as long as the slot, 100
    assert pos[:, 0].min() == -grid / 2 and pos[:, 0].max() == grid / 2     # the grid is centred across
    assert pos[:, 2].min() == -190 and pos[:, 2].max() == 190               # the bars bring it to the full height
    cells = [-grid / 2 + 40 * i + 5 * i for i in range(3)]
    for edge in cells[1:]:                                                   # a divider starts after every cell but the last
        assert (edge - 5) in set(pos[:, 0])
    assert len(pos) == 8 * (2 + 2 * 2)                                       # two bars and 2 + 2 dividers


def test_the_grille_needs_a_slot_and_fits_inside():
    with pytest.raises(ScanError, match="needs a slot"):
        spec(slot=None, grille=GRILLE)
    with pytest.raises(ScanError, match="more than the"):
        spec(grille={**GRILLE, "cell": 200})
    with pytest.raises(ScanError, match="less than the grid"):
        spec(grille={**GRILLE, "height": 100})
    assert build_tunnel(spec(grille=None))["grille"]["indices"] == []


def test_the_real_tunnel_has_the_owners_plates_and_grille():
    built = build_tunnel(load_spec())
    pos = np.array(built["strips"]["positions"]).reshape(-1, 3)
    assert {4240, 4430, 5480, 5670} <= set(pos[:, 1])
    grille = np.array(built["grille"]["positions"]).reshape(-1, 3)
    assert grille[:, 0].max() - grille[:, 0].min() == 1020 and grille[:, 2].max() - grille[:, 2].min() == 1060
    assert sorted(set(grille[:, 1])) == [255, 445]


def test_tap_markers_are_moved_into_the_tunnel_frame_and_off_tunnel_ones_dropped():
    built = build_tunnel(spec(), {"p1": [10 + 5, -500 + 1200, -30 + 40], "p2": None, "extra": [0, -9999, 0]})
    assert [t["name"] for t in built["taps"]] == ["p1"]
    tap = built["taps"][0]
    assert tap["point_mm"] == [5, 1200, 40] and tap["u_mm"] == 1200 and len(tap["ring"]) == RING_POINTS * 3
    assert build_tunnel(spec())["taps"] == []


# ---------------------------------------------------------------- the closed service hatch

def test_a_closed_access_keeps_the_wall_whole_and_adds_a_cover_on_top():
    open_hole = build_tunnel(spec(access={"wall": "top", "shape": "circle", "u_centre": 2400, "across_centre": 20, "diameter": 200}))
    closed = build_tunnel(spec(access={"wall": "top", "shape": "circle", "u_centre": 2400, "across_centre": 20, "diameter": 200, "closed": True}))
    assert open_hole["cover"]["indices"] == [] and len(closed["indices"]) > len(open_hole["indices"])      # the hole is not cut
    pos = np.array(closed["cover"]["positions"]).reshape(-1, 3)
    assert pos[:, 2].min() == SIZE / 2 and pos[:, 2].max() == SIZE / 2 + WALL            # a lid one wall thick on the outside
    assert pos[:, 0].max() - pos[:, 0].min() == pytest.approx(2 * (100 + 40), abs=0.2)   # 40 mm wider than the hole all round
    assert (pos[:, 0].max() + pos[:, 0].min()) / 2 == pytest.approx(20, abs=0.2) and sorted(set(pos[:, 1]))[0] == pytest.approx(2400 - 140, abs=0.2)
    assert closed["realised"]["access"]["closed"] is True
    assert tunnel_mesh(closed).vertices.shape[0] > len(closed["positions"]) // 3          # the cover is part of the mesh


def test_a_cover_only_goes_on_the_top_wall():
    with pytest.raises(ScanError, match="only built on the top wall"):
        spec(access={"wall": "+x", "shape": "circle", "u_centre": 2400, "diameter": 100, "closed": True})
    with pytest.raises(ScanError, match="true or false"):
        spec(access={"wall": "top", "shape": "circle", "u_centre": 2400, "diameter": 100, "closed": "yes"})


def test_the_real_tunnel_has_its_service_hatch_closed_and_marked():
    built = build_tunnel(load_spec())
    pos = np.array(built["cover"]["positions"]).reshape(-1, 3)
    assert built["realised"]["access"]["closed"] is True and len(pos) > 0
    assert pos[:, 2].min() == 530 and pos[:, 1].min() == pytest.approx(2440 - 265, abs=0.2)
