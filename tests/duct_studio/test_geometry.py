"""Mesh geometry: winding, volume, bounds, face names, planes and dimensions."""
import math

import numpy as np
import pytest

from duct_studio.geometry import ROUND_SEGMENTS, build_model, build_part_mesh, dimension_table, part_dimensions
from duct_studio.spec import AXES, Part, load_spec, parse_spec
from tests.duct_studio.conftest import SAMPLE_SPEC


def round_part(axis="+x", od=500.0, od_end=None, wall=5.0, length=1000.0, origin=(0, 0, 0)):
    return Part(id="r", label="r", kind="round_tube", material="metal", origin=origin, axis=axis,
                length=length, wall=wall, od=od, od_end=od_end or od)


def rect_part(axis="+z", size=(800.0, 600.0), size_end=None, wall=100.0, length=2000.0, origin=(0, 0, 0)):
    return Part(id="q", label="q", kind="rect_tube", material="brick", origin=origin, axis=axis,
                length=length, wall=wall, size=size, size_end=size_end or size)


def arrays(mesh):
    pos = np.array(mesh["positions"]).reshape(-1, 3)
    idx = np.array(mesh["indices"]).reshape(-1, 3)
    return pos, idx


def signed_volume(mesh):
    """Divergence theorem: positive only if every triangle is wound with its normal pointing outward."""
    pos, idx = arrays(mesh)
    a, b, c = pos[idx[:, 0]], pos[idx[:, 1]], pos[idx[:, 2]]
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6)


def round_volume(od0, od1, wall, length):
    """Exact volume of the polygonal (72-sided) hollow cone frustum."""
    polygon = ROUND_SEGMENTS / 2 / math.pi * math.sin(2 * math.pi / ROUND_SEGMENTS)  # polygon area / circle area

    def area(d):
        return math.pi * d * d / 4 * polygon

    def frustum(d0, d1):
        a0, a1 = area(d0), area(d1)
        return length / 3 * (a0 + a1 + math.sqrt(a0 * a1))

    return frustum(od0, od1) - frustum(od0 - 2 * wall, od1 - 2 * wall)


def rect_volume(size, size_end, wall, length):
    def frustum(a0, b0, a1, b1):
        return length / 6 * (a0 * b0 + a1 * b1 + (a0 + a1) * (b0 + b1))

    outer = frustum(*size, *size_end)
    if not wall:
        return outer
    return outer - frustum(size[0] - 2 * wall, size[1] - 2 * wall, size_end[0] - 2 * wall, size_end[1] - 2 * wall)


@pytest.mark.parametrize("axis", sorted(AXES))
def test_round_tube_volume_and_extent_for_every_axis(axis):
    part = round_part(axis=axis, od=500, od_end=400, wall=10, origin=(100, 200, 300))
    mesh = build_part_mesh(part)
    assert signed_volume(mesh) == pytest.approx(round_volume(500, 400, 10, 1000), rel=1e-4)  # positions are rounded to 0.01 mm
    pos, _ = arrays(mesh)
    direction = np.array(AXES[axis][0])
    along = (pos - np.array(part.origin)) @ direction
    assert along.min() == pytest.approx(0, abs=0.01) and along.max() == pytest.approx(1000, abs=0.01)


@pytest.mark.parametrize("axis", sorted(AXES))
@pytest.mark.parametrize("wall", [100.0, 0.0])
def test_rect_tube_volume_for_every_axis_hollow_and_solid(axis, wall):
    part = rect_part(axis=axis, size=(800, 600), size_end=(500, 400), wall=wall)
    assert signed_volume(build_part_mesh(part)) == pytest.approx(rect_volume((800, 600), (500, 400), wall, 2000), rel=1e-9)


def test_solid_round_part_volume():
    mesh = build_part_mesh(round_part(wall=0, od=300, length=500))
    polygon = ROUND_SEGMENTS / 2 / math.pi * math.sin(2 * math.pi / ROUND_SEGMENTS)
    assert signed_volume(mesh) == pytest.approx(math.pi * 150**2 * polygon * 500, rel=1e-4)


def test_face_names_round_and_rect():
    assert [f["name"] for f in build_part_mesh(round_part())["faces"]] == ["outer", "inner", "end_start", "end_end"]
    assert [f["name"] for f in build_part_mesh(round_part(wall=0))["faces"]] == ["outer", "end_start", "end_end"]
    names = [f["name"] for f in build_part_mesh(rect_part(axis="+x"))["faces"]]
    # a part along x has no side faces normal to x, only ends
    sides = {f"{kind}_{d}" for kind in ("outer", "inner") for d in ("+y", "-y", "+z", "-z")}
    assert set(names) == sides | {"end_start", "end_end"}


def test_rect_side_face_normals_match_their_names():
    mesh = build_part_mesh(rect_part(axis="+z"))
    for face in mesh["faces"]:
        if face["name"].startswith("outer_"):
            sign = 1 if "+" in face["name"] else -1
            axis = "xyz".index(face["name"][-1])
            assert face["plane"]["normal"][axis] == pytest.approx(sign, abs=1e-9)
        if face["name"].startswith("inner_"):
            sign = 1 if "+" in face["name"] else -1
            axis = "xyz".index(face["name"][-1])
            assert face["plane"]["normal"][axis] == pytest.approx(-sign, abs=1e-9)


def test_end_faces_point_away_from_the_part():
    for axis in AXES:
        mesh = build_part_mesh(rect_part(axis=axis))
        faces = {f["name"]: f for f in mesh["faces"]}
        direction = np.array(AXES[axis][0])
        assert np.dot(faces["end_start"]["plane"]["normal"], direction) == pytest.approx(-1)
        assert np.dot(faces["end_end"]["plane"]["normal"], direction) == pytest.approx(1)


def test_curved_faces_are_not_planar_and_flat_faces_have_orthonormal_planes():
    mesh = build_part_mesh(round_part())
    faces = {f["name"]: f for f in mesh["faces"]}
    assert not faces["outer"]["planar"] and faces["outer"]["plane"] is None
    for name in ("end_start", "end_end"):
        plane = faces[name]["plane"]
        n, u, v = (np.array(plane[k]) for k in ("normal", "u", "v"))
        assert np.dot(u, v) == pytest.approx(0, abs=1e-6) and np.dot(u, n) == pytest.approx(0, abs=1e-6)
        assert np.cross(u, v) @ n == pytest.approx(1, abs=1e-5)


def test_face_areas():
    faces = {f["name"]: f for f in build_part_mesh(rect_part(size=(800, 600), wall=100, length=2000))["faces"]}
    assert faces["outer_+x"]["area_mm2"] == pytest.approx(600 * 2000)
    assert faces["inner_+x"]["area_mm2"] == pytest.approx(400 * 2000)
    assert faces["end_start"]["area_mm2"] == pytest.approx(800 * 600 - 600 * 400)


def test_tri_face_covers_every_triangle_and_ids_are_unique():
    mesh = build_part_mesh(rect_part())
    assert len(mesh["tri_face"]) == len(mesh["indices"]) // 3
    assert set(mesh["tri_face"]) == set(range(len(mesh["faces"])))
    ids = [f["id"] for f in mesh["faces"]]
    assert len(ids) == len(set(ids)) and ids[0].startswith("q/")


def test_dimensions_round_and_tapered_rect():
    dims = {d["id"]: d for d in part_dimensions(round_part(od=500, od_end=400, wall=10, length=1000))}
    assert dims["r/length"]["value"] == 1000 and dims["r/diameter"]["label"] == "ID"
    assert dims["r/diameter"]["value"] == 480 and dims["r/diameter_end"]["value"] == 380      # inside, not outside
    p0, p1 = np.array(dims["r/length"]["p0"]), np.array(dims["r/length"]["p1"])
    assert np.linalg.norm(p1 - p0) == pytest.approx(1000)
    dims = {d["id"]: d for d in part_dimensions(rect_part(size=(800, 600), size_end=(500, 400), wall=100))}
    assert {"q/width", "q/depth", "q/width_end", "q/depth_end"} <= set(dims)
    assert (dims["q/width"]["value"], dims["q/depth"]["value"]) == (600, 400)                  # inside = outside - 2 x wall
    assert (dims["q/width_end"]["value"], dims["q/depth_end"]["value"]) == (300, 200)
    assert dims["q/width"]["label"] == "W (in)"
    plain = {d["id"] for d in part_dimensions(rect_part())}
    assert "q/width_end" not in plain


def test_solid_parts_show_their_whole_section_and_round_solids_show_od():
    solid = {d["id"]: d for d in part_dimensions(rect_part(size=(800, 600), wall=0))}
    assert solid["q/width"]["value"] == 800 and solid["q/width"]["label"] == "W"
    assert {d["id"]: d for d in part_dimensions(round_part(od=300, wall=0))}["r/diameter"]["label"] == "OD"


def test_table_lists_inside_first_then_wall_and_outside_for_reference():
    spec = parse_spec({"parts": [{"id": "t", "kind": "rect_tube", "material": "brick", "origin": [0, 0, 0], "axis": "-z",
                                  "length": 2442, "inside": [1475, 830], "wall": 230}]})
    rows = [(r["name"], r["value"]) for r in dimension_table(spec)]
    assert rows == [("L", 2442), ("W (in)", 1475), ("D (in)", 830), ("bottom above floor", -2442), ("top above floor", 0), ("wall", 230), ("outer W", 1935), ("outer D", 1290)]


def test_starter_model_builds_and_has_both_materials():
    spec = load_spec(SAMPLE_SPEC)
    model = build_model(spec)
    assert {p["material"] for p in model["parts"]} == {"metal", "brick"}
    assert model["bounds"]["max"][2] == pytest.approx(38100)
    for part in model["parts"]:
        assert signed_volume(part) > 0
    rows = dimension_table(spec)
    assert any(r["part"] == "chimney" and r["name"] == "L" and r["value"] == 38100 for r in rows)
    assert any(r["name"] == "wall" for r in rows)


TRACK = {"id": "t", "kind": "rect_tube", "material": "brick", "origin": [0, 0, 0], "axis": "-z",
         "length": 2442, "inside": [1475, 830], "wall": 230}


def test_floor_z_defaults_to_zero_and_heights_count_from_it():
    assert parse_spec({"parts": []}).floor_z == 0
    spec = parse_spec({"floor_z": -2442, "parts": [TRACK]})
    assert build_model(spec)["floor_z"] == -2442
    rows = {r["name"]: r["value"] for r in dimension_table(spec)}
    assert rows["bottom above floor"] == 0 and rows["top above floor"] == 2442


def test_floor_z_must_be_a_number():
    from duct_studio.spec import SpecError
    with pytest.raises(SpecError):
        parse_spec({"floor_z": "low", "parts": []})
