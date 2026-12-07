"""Plan 5, stage J2: a hole through the side of an arch_tube (a branch joining the tunnel from the side)."""
import math

import numpy as np
import pytest

from duct_studio.fusion_export import export_data
from duct_studio.geometry import build_model, build_part_mesh, dimension_table, opening_cutter
from duct_studio.spec import SpecError, parse_spec

TUNNEL = {"id": "tun", "kind": "arch_tube", "material": "brick", "origin": [0, 0, 0], "axis": "+y",
          "length": 12230, "inside": [900, 980], "wall": 150}
HOLE = {"id": "side", "part": "tun", "wall": "+x", "width": 830, "center": 595, "bottom": 0, "height_inner": 930}


def raw_spec(**hole):
    return {"floor_z": 0, "parts": [TUNNEL], "openings": [{**HOLE, **hole}]}


def volume(part):
    pos = np.array(part["positions"]).reshape(-1, 3)
    idx = np.array(part["indices"]).reshape(-1, 3)
    a, b, c = pos[idx[:, 0]], pos[idx[:, 1]], pos[idx[:, 2]]
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6)


def part_of(**hole):
    return build_model(parse_spec(raw_spec(**hole)))["parts"][0]


def solid():
    return build_model(parse_spec({"parts": [TUNNEL]}))["parts"][0]


@pytest.mark.parametrize("change, message", [
    ({"wall": "+y"}, "sides face the other"),
    ({"height_outer": 900}, "straight through"),
    ({"center": 300}, "inside the 12230.0 mm length"),
    ({"center": 12000}, "inside the 12230.0 mm length"),
])
def test_spec_rules_for_a_hole_in_an_arch_tube(change, message):
    with pytest.raises(SpecError, match=message):
        parse_spec(raw_spec(**change))


@pytest.mark.parametrize("change", [{"height_inner": 1000}, {"bottom": 600, "height_inner": 700}])
def test_a_hole_must_start_in_the_straight_side_and_end_below_the_arch_top(change):
    with pytest.raises(ValueError, match="straight side"):
        build_model(parse_spec(raw_spec(**change)))


def test_the_hole_makes_its_own_faces_and_leaves_the_wall_faces_in_pieces():
    part = part_of()
    names = [f["name"] for f in part["faces"]]
    assert {"opening_side_left", "opening_side_right", "opening_side_top", "opening_side_bottom"} <= set(names)
    faces = {f["name"]: f for f in part["faces"]}
    assert faces["opening_side_top"]["area_mm2"] == pytest.approx(830 * (math.sqrt(600 ** 2 - 400 ** 2) - math.sqrt(450 ** 2 - 400 ** 2)), rel=1e-3)
    assert faces["opening_side_bottom"]["area_mm2"] == pytest.approx(830 * 150, rel=1e-6)
    # no outside or inside side wall remains in the hole's range above the floor
    pos = np.array(part["positions"]).reshape(-1, 3)
    idx = np.array(part["indices"]).reshape(-1, 3)
    for name in ("outer_+x", "inner_+x"):
        index = names.index(name)
        corners = pos[idx[np.array(part["tri_face"]) == index]].reshape(-1, 3)
        inside_hole = (corners[:, 1] > 180 + 1e-6) & (corners[:, 1] < 1010 - 1e-6)
        assert not np.any(inside_hole & (corners[:, 2] > 1e-6))


def test_the_cut_removes_the_wall_over_the_hole_and_nothing_else():
    low = part_of(height_inner=400)                     # inside the straight side: a plain box through the wall
    assert volume(solid()) - volume(low) == pytest.approx(830 * 150 * 400, rel=1e-4)
    tall = part_of()                                    # through the arch as well
    removed = volume(solid()) - volume(tall)
    spring, r_in, r_out, top = 530, 450, 600, 930
    straight = 150 * spring
    z = np.linspace(0, top - spring, 20001)          # height above the springing
    arch = float(np.trapezoid(np.sqrt(r_out ** 2 - z ** 2) - np.sqrt(r_in ** 2 - z ** 2), z))   # wall area between the circles
    assert removed == pytest.approx(830 * (straight + arch), rel=1e-2)
    assert arch > 0


def test_edges_are_found_around_the_hole():
    part = part_of()
    ids = {e["id"] for e in part["edges"]}
    assert "tun/edge:opening_side_top~opening_side_left" in ids or "tun/edge:opening_side_left~opening_side_top" in ids
    lengths = [e["length_mm"] for e in part["edges"] if "opening_side_bottom" in e["id"] and "opening_side_left" in e["id"]]
    assert lengths and lengths[0] == pytest.approx(150)


def test_dimension_lines_and_table_state_the_hole_in_mm():
    spec = parse_spec(raw_spec())
    lines = {d["label"]: d for d in build_model(spec)["parts"][0]["dimensions"] if d["id"].startswith("tun/side_")}
    assert lines["opening W"]["value"] == 830 and lines["opening H"]["value"] == 930 and lines["opening from start"]["value"] == 180
    rows = {r["name"]: r["value"] for r in dimension_table(spec)}
    assert rows["opening side from start"] == 180 and rows["opening side W"] == 830 and rows["opening side H"] == 930


def test_cutter_profile_lies_across_the_tunnel_through_the_hole_centre():
    spec = parse_spec(raw_spec())
    cutter = opening_cutter(spec.parts[0], spec.openings[0], spec.floor_z)
    assert {round(p[1], 3) for p in cutter["profile_mm"]} == {595}
    assert sorted({round(p[0], 3) for p in cutter["profile_mm"]}) == [0, 610]
    assert sorted({round(p[2], 3) for p in cutter["profile_mm"]}) == [0, 930]
    assert cutter["t"] == [0.0, 1.0, 0.0] and cutter["width_mm"] == 830


def test_fusion_data_sketches_the_hole_on_a_plane_across_the_tunnel():
    exported = export_data(parse_spec(raw_spec()))["parts"][0]
    opening = exported["openings"][0]
    assert opening["plane"] == "XY" and opening["offset_mm"] == pytest.approx(595) and opening["width_mm"] == 830
    assert [p[2] for p in opening["profile_mm"]] == pytest.approx([595] * 4)


def test_a_hole_in_the_left_side_works_too():
    part = part_of(wall="-x")
    assert any(f["name"] == "opening_side_top" for f in part["faces"])
    assert volume(solid()) - volume(part) == pytest.approx(volume(solid()) - volume(part_of()), rel=2e-2)
