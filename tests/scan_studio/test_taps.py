"""Placement, the P1 / P2 markers and the cross-section area at a tap.

All on synthetic boxes with known areas (see conftest.hollow_box); the owner's real scan never enters the tests.
Model frame: a 2.0 x 0.5 x 0.3 m glTF box is 2000 long in X, 300 wide in Y and 500 high in Z, so a cut across X
is 300 x 500 = 150,000 mm2 outside and (with the 5 mm default wall) 290 x 490 = 142,100 mm2 inside.
"""
import numpy as np
import pytest
import trimesh

from scan_studio.scan import (ScanError, check_taps, composed_config, duct_axis, load_scan, load_taps, move_scan,
                              report_csv, save_taps, set_placement, set_wall, tap_area, taps_report)
from tests.scan_studio.conftest import write_scan

OUTER = 300 * 500
FLOW = 290 * 490
TOP_CENTRE = [0, 0, 250]          # on the top face, half way along the duct


@pytest.fixture
def solid(tmp_path):
    return write_scan(tmp_path / "solid", mesh=trimesh.creation.box(extents=(2.0, 0.5, 0.3)))


# ---- placement ----

def test_move_shifts_the_scan_and_is_saved(solid):
    scan = move_scan(solid, [100, 0, -50])
    assert scan.config["offset_mm"] == pytest.approx([100, 0, -50])
    assert scan.centre_mm == pytest.approx([100, 0, -50], abs=0.2)
    assert load_scan(solid).config["offset_mm"] == pytest.approx([100, 0, -50])        # read back from scan.yaml
    assert "offset_mm" in (solid / "scan.yaml").read_text(encoding="utf-8")


def test_turn_is_about_the_scans_own_centre(solid):
    set_placement(solid, [500, 200, 0], 0)
    scan = move_scan(solid, [0, 0, 0], 90)
    assert scan.centre_mm == pytest.approx([500, 200, 0], abs=0.3)                       # the centre stays put
    (x0, y0, _), (x1, y1, _) = scan.bounds_mm
    assert (x1 - x0, y1 - y0) == pytest.approx((300, 2000), abs=0.3)                     # the long side now runs along Y
    assert scan.config["rotate_deg"] == pytest.approx(90)


def test_turns_and_shifts_add_up(solid):
    move_scan(solid, [10, 0, 0], 30)
    scan = move_scan(solid, [0, 5, 0], 60)
    assert scan.config["rotate_deg"] == pytest.approx(90)
    assert scan.centre_mm == pytest.approx([10, 5, 0], abs=0.3)


def test_composed_config_is_the_same_as_a_turn_then_a_shift():
    config = {"offset_mm": [100.0, 0.0, 0.0], "rotate_deg": 0.0}
    moved = composed_config(config, [100.0, 0.0, 0.0], [0, 0, 7], 180)
    assert moved["rotate_deg"] == pytest.approx(180) and moved["offset_mm"] == pytest.approx([100, 0, 7], abs=1e-9)


@pytest.mark.parametrize("shift, turn", [([1, 2], 0), ([1, 2, "a"], 0), ([0, 0, 0], float("nan")), ([0, 0, 0], "left")])
def test_bad_moves_are_rejected(solid, shift, turn):
    with pytest.raises(ScanError):
        move_scan(solid, shift, turn)


def test_set_placement_and_wall_are_checked(solid):
    assert set_placement(solid, [1, 2, 3], 45).config["rotate_deg"] == 45
    with pytest.raises(ScanError):
        set_placement(solid, [1, 2], 0)
    assert set_wall(solid, 8).config["wall_mm"] == 8
    for bad in (-1, float("nan"), None):
        with pytest.raises(ScanError, match="wall_mm"):
            set_wall(solid, bad)


def test_placement_is_applied_when_the_scan_loads(tmp_path):
    folder = write_scan(tmp_path / "s", "offset_mm: [0, 0, 100]\nrotate_deg: 90",
                        mesh=trimesh.creation.box(extents=(2.0, 0.5, 0.3)))
    (x0, y0, z0), (x1, y1, z1) = load_scan(folder).bounds_mm
    assert (x1 - x0, y1 - y0) == pytest.approx((300, 2000), abs=0.3) and (z0 + z1) / 2 == pytest.approx(100, abs=0.3)


def test_the_glb_for_the_browser_is_not_placed(solid):
    from scan_studio.scan import to_glb
    scan = move_scan(solid, [500, 0, 0])
    back = trimesh.load(trimesh.util.wrap_as_stream(to_glb(scan)), file_type="glb", force="scene")
    assert back.bounds[0][0] == pytest.approx(-1.0, abs=1e-3)       # still centred: the page applies the placement


# ---- markers ----

def test_taps_round_trip(tmp_path):
    assert load_taps(tmp_path) == {"p1": None, "p2": None}
    saved = save_taps(tmp_path, {"p1": [1, 2, 3.456], "p2": None})
    assert saved == {"p1": [1.0, 2.0, 3.46], "p2": None} and load_taps(tmp_path) == saved


@pytest.mark.parametrize("raw", [{"p3": [0, 0, 0]}, {"p1": [1, 2]}, {"p1": [1, 2, "x"]}, {"p1": "here"}, ["p1"],
                                 {"p1": [1, 2, float("inf")]}])
def test_bad_taps_are_rejected(raw):
    with pytest.raises(ScanError):
        check_taps(raw)


def test_broken_taps_file_is_reported(tmp_path):
    (tmp_path / "taps.yaml").write_text("p1: [", encoding="utf-8")
    with pytest.raises(ScanError, match="taps.yaml"):
        load_taps(tmp_path)


# ---- the area at a tap ----

def test_solid_duct_gives_outer_area_and_flow_area_from_the_wall(solid):
    result = tap_area(load_scan(solid), TOP_CENTRE, "x")
    assert result["method"] == "mesh section" and result["planes_used"] == 5
    assert result["outer_area_mm2"] == pytest.approx(OUTER, rel=1e-3)
    assert result["flow_area_mm2"] == pytest.approx(FLOW, rel=1e-3)           # 5 mm off every side
    assert result["equivalent_diameter_mm"] == pytest.approx(2 * np.sqrt(FLOW / np.pi), rel=1e-3)
    assert result["spread_percent"] < 0.1 and result["warnings"] == []
    assert result["slab"]["difference_percent"] == pytest.approx(0, abs=1.0)  # the point-cloud check agrees
    assert {round(p[0]) for p in result["outline"]} == {0}                    # the outline lies on the cut plane


def test_wall_thickness_changes_only_the_flow_area(solid):
    scan = load_scan(solid)
    none = tap_area(scan, TOP_CENTRE, "x", wall_mm=0)
    assert none["flow_area_mm2"] == pytest.approx(none["outer_area_mm2"])
    thick = tap_area(scan, TOP_CENTRE, "x", wall_mm=20)
    assert thick["flow_area_mm2"] == pytest.approx(260 * 460, rel=1e-3) and thick["outer_area_mm2"] == none["outer_area_mm2"]
    with pytest.raises(ScanError, match="no flow area"):
        tap_area(scan, TOP_CENTRE, "x", wall_mm=200)
    with pytest.raises(ScanError, match="wall_mm"):
        tap_area(scan, TOP_CENTRE, "x", wall_mm=-1)


def test_a_scan_with_both_surfaces_uses_the_measured_inside(scan_dir):
    result = tap_area(load_scan(scan_dir), TOP_CENTRE, "x")
    assert result["outer_area_mm2"] == pytest.approx(OUTER, rel=1e-3)
    assert result["flow_area_mm2"] == pytest.approx(200 * 400, rel=1e-3)      # the hole, not the wall offset
    assert result["flow_source"] == "measured inside surface"


def test_median_of_five_planes_is_the_value_at_the_marker(tmp_path):
    # a tapering duct: 300 wide, 500 high at x = -1000 growing to 700 high at x = +1000 (area 300 * (600 + 0.1 x))
    corners = [(x, y, z) for x, h in ((-1000, 500), (1000, 700)) for y in (-150, 150) for z in (-h / 2, h / 2)]
    folder = write_scan(tmp_path / "taper", "up: z\nunits: mm", mesh=trimesh.convex.convex_hull(np.array(corners, float)))
    scan = load_scan(folder)
    result = tap_area(scan, [0, 0, 300], "x")
    assert result["outer_area_mm2"] == pytest.approx(300 * 600, rel=2e-3)
    assert result["outer_min_mm2"] < result["outer_area_mm2"] < result["outer_max_mm2"]
    assert 1.0 < result["spread_percent"] < 3.0
    assert tap_area(scan, [-500, 0, 275], "x")["outer_area_mm2"] == pytest.approx(300 * 550, rel=2e-3)


def test_gap_in_the_mesh_falls_back_to_the_point_cloud_slab(tmp_path):
    box = trimesh.creation.box(extents=(2.0, 0.5, 0.3))
    side_triangle = int(np.argmax(box.face_normals[:, 1] > 0.9))    # a triangle of a long side wall: every cut crosses it
    box.update_faces(np.arange(len(box.faces)) != side_triangle)
    result = tap_area(load_scan(write_scan(tmp_path / "gap", mesh=box)), TOP_CENTRE, "x")
    assert result["method"].startswith("point-cloud slab") and result["planes_used"] == 0
    assert any("no closed outline" in w for w in result["warnings"])
    assert 0 < result["outer_area_mm2"] <= OUTER * 1.001               # a hull of what remains can only be smaller


def test_marker_off_the_scan_is_an_error(solid):
    scan = load_scan(solid)
    with pytest.raises(ScanError, match="not on the scan"):
        tap_area(scan, [0, 5000, 0], "x")
    with pytest.raises(ScanError, match="marker"):
        tap_area(scan, [0, 0], "x")
    with pytest.raises(ScanError, match="marker"):
        tap_area(scan, [0, 0, float("nan")], "x")


def test_the_fitted_axis_follows_a_duct_that_is_turned(solid):
    set_placement(solid, [0, 0, 0], 30)
    scan = load_scan(solid)
    assert duct_axis(scan) == pytest.approx([np.cos(np.radians(30)), np.sin(np.radians(30)), 0], abs=0.01)
    square = tap_area(scan, TOP_CENTRE, "fit")
    skew = tap_area(scan, TOP_CENTRE, "x")                              # cutting square to the model's X is a slanted cut
    assert square["outer_area_mm2"] == pytest.approx(OUTER, rel=5e-3)
    assert skew["outer_area_mm2"] == pytest.approx(OUTER / np.cos(np.radians(30)), rel=5e-3)


def test_axis_is_checked(solid):
    with pytest.raises(ScanError, match="axis"):
        tap_area(load_scan(solid), TOP_CENTRE, "w")
    with pytest.raises(ScanError, match="non-zero"):
        tap_area(load_scan(solid), TOP_CENTRE, [0, 0, 0])


def test_stray_piece_of_scan_in_the_same_slab_is_ignored(tmp_path):
    main = trimesh.creation.box(extents=(2.0, 0.5, 0.3))
    stray = trimesh.creation.box(extents=(1.0, 0.4, 0.4))
    stray.apply_translation([0, 0, 0.0])
    stray.apply_translation([0, 0.9, 0])                                # 900 mm to the side, same X range
    scan = load_scan(write_scan(tmp_path / "two", mesh=trimesh.util.concatenate([main, stray])))
    slab = tap_area(scan, TOP_CENTRE, "x")["slab"]
    assert slab["outer_area_mm2"] == pytest.approx(OUTER, rel=0.01)     # the hull is of the duct alone


# ---- the report ----

def test_report_has_both_taps_distance_and_ratio(tmp_path):
    corners = [(x, y, z) for x, h in ((-1000, 500), (1000, 700)) for y in (-150, 150) for z in (-h / 2, h / 2)]
    folder = write_scan(tmp_path / "taper", "up: z\nunits: mm", mesh=trimesh.convex.convex_hull(np.array(corners, float)))
    taps = {"p1": [-400, 0, 270], "p2": [400, 0, 330]}
    report = taps_report(load_scan(folder), taps, "x", wall_mm=0)
    assert report["distance_along_axis_mm"] == pytest.approx(800)
    assert report["distance_mm"] == pytest.approx(np.hypot(800, 60), abs=0.1)
    assert report["flow_area_ratio_p2_p1"] == pytest.approx(300 * 640 / (300 * 560), rel=3e-3)
    lines = report_csv(report).splitlines()
    assert lines[0].startswith("tap,x_mm") and lines[1].startswith("p1,-400.0") and lines[2].startswith("p2,400.0")
    assert "flow_area_ratio_p2_p1" in lines[-1]


def test_report_names_the_tap_that_is_missing_or_off_the_scan(solid):
    report = taps_report(load_scan(solid), {"p1": TOP_CENTRE, "p2": None}, "x")
    assert report["taps"]["p2"] == {"error": "not marked yet"} and "flow_area_mm2" in report["taps"]["p1"]
    assert "flow_area_ratio_p2_p1" not in report and "distance_mm" not in report
    off = taps_report(load_scan(solid), {"p1": TOP_CENTRE, "p2": [0, 5000, 0]}, "x")
    assert "not on the scan" in off["taps"]["p2"]["error"]
    assert "not marked yet" in report_csv(report)


# ---- quick repeated moves (the page fires one request per click, and the server is threaded) ----

def test_many_moves_at_once_all_count(solid):
    import threading
    errors = []

    def nudge():
        try:
            move_scan(solid, [10, 0, 0])
        except Exception as exc:   # collected: a thread's exception would otherwise vanish
            errors.append(exc)

    threads = [threading.Thread(target=nudge) for _ in range(12)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert errors == []
    assert load_scan(solid).config["offset_mm"] == pytest.approx([120, 0, 0])      # none overwrote another


def test_moving_does_not_copy_the_texture(tmp_path):
    box = trimesh.creation.box(extents=(2.0, 0.5, 0.3))
    image = np.full((64, 64, 3), 120, np.uint8)
    from PIL import Image
    box.visual = trimesh.visual.TextureVisuals(uv=np.zeros((len(box.vertices), 2)), image=Image.fromarray(image))
    folder = write_scan(tmp_path / "textured", mesh=box)
    scan = load_scan(folder)
    moved = move_scan(folder, [5, 0, 0])
    assert moved.meshes[0].visual is moved.base_meshes[0].visual                    # shared, not copied per move
    assert moved.base_meshes is scan.base_meshes                                    # the file is not read again
