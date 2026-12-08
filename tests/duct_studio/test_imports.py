"""Imports: the metal tunnel from Scan Studio, placed on the end face of a part."""
import copy
import json

import numpy as np
import pytest

from duct_studio.geometry import build_model
from duct_studio.imports import attach_point, place_import
from duct_studio.spec import SpecError, load_spec, parse_spec

PART = {"id": "tun", "kind": "arch_tube", "material": "brick", "origin": [0, 0, 0], "axis": "+y", "length": 5000,
        "inside": [900, 980], "wall": 150}
IMPORT = {"id": "metal", "source": "scan_tunnel", "attach": {"part": "tun", "end": "end"}}


def spec_with(part=None, item=None, floor_z=0):
    return parse_spec({"floor_z": floor_z, "parts": [{**PART, **(part or {})}], "imports": [{**IMPORT, **(item or {})}]})


def positions(placed):
    return np.array(placed["model"]["positions"]).reshape(-1, 3)


# ---------------------------------------------------------------- the spec rules

@pytest.mark.parametrize("item, message", [
    ({"source": "nowhere"}, "source"),
    ({"attach": {"part": "ghost", "end": "end"}}, "attach.part"),
    ({"attach": {"part": "tun", "end": "middle"}}, "attach.end"),
    ({"attach": "tun"}, "attach"),
    ({"offset": [1, 2]}, "offset"),
    ({"material": "wood"}, "material"),
    ({"id": "tun"}, "differ from the part ids"),
    ({"id": "bad id"}, "id"),
])
def test_bad_imports_are_refused_with_the_field_named(item, message):
    with pytest.raises(SpecError, match=message):
        spec_with(item=item)


def test_only_horizontal_parts_can_be_attached_to():
    with pytest.raises(SpecError, match="only horizontal parts"):
        parse_spec({"parts": [{"id": "up", "kind": "round_tube", "material": "metal", "origin": [0, 0, 0], "axis": "+z", "length": 1000,
                               "od": 500, "wall": 5}], "imports": [{**IMPORT, "attach": {"part": "up", "end": "end"}}]})


def test_two_imports_may_not_share_an_id():
    raw = {"parts": [PART], "imports": [IMPORT, IMPORT]}
    with pytest.raises(SpecError, match="unique"):
        parse_spec(raw)


def test_a_model_without_imports_still_works():
    assert parse_spec({"parts": [PART]}).imports == ()
    assert build_model(parse_spec({"parts": [PART]}))["imports"] == []


# ---------------------------------------------------------------- the placement

def test_the_start_face_sits_on_the_end_face_of_the_part():
    spec = spec_with()
    placed = place_import(spec, spec.imports[0])
    pos = positions(placed)
    start = pos[np.abs(pos[:, 1] - 5000) < 0.1]                   # the start ring: all the points at the end face
    assert len(start) == 192 and pos[:, 1].min() == pytest.approx(5000, abs=0.1)
    assert start[:, 0].mean() == pytest.approx(0, abs=1)           # centred on the part's centre line
    assert pos[:, 1].max() == pytest.approx(5000 + 6000, abs=0.1)  # runs 6000 mm away from it
    assert placed["direction"] == [0, 1, 0]


def test_the_inside_of_the_floor_sits_on_the_floor():
    for floor_z in (0, 40):
        spec = spec_with(floor_z=floor_z)
        pos = positions(place_import(spec, spec.imports[0]))
        assert pos[:, 2].min() == pytest.approx(floor_z - 5, abs=0.2)           # the outside bottom is one wall below the floor
        assert pos[:, 2].max() == pytest.approx(floor_z - 5 + 1060, abs=0.2)


def test_the_offset_moves_the_whole_model():
    base = positions(place_import(spec_with(), spec_with().imports[0]))
    moved_spec = spec_with(item={"offset": [10, -20, 30]})
    moved = positions(place_import(moved_spec, moved_spec.imports[0]))
    assert np.allclose(moved - base, [10, -20, 30], atol=0.2)


@pytest.mark.parametrize("axis, end, direction", [("+y", "end", (0, 1)), ("-y", "end", (0, -1)), ("+x", "end", (1, 0)), ("-x", "end", (-1, 0)),
                                                  ("+y", "start", (0, -1)), ("-x", "start", (1, 0))])
def test_the_model_runs_away_from_the_part_in_every_horizontal_direction(axis, end, direction):
    spec = spec_with(part={"axis": axis, "origin": [100, 200, 0]}, item={"attach": {"part": "tun", "end": end}})
    placed = place_import(spec, spec.imports[0])
    point, run = attach_point(spec, spec.imports[0])
    assert run[:2] == pytest.approx(direction)
    pos = positions(placed)
    along = (pos[:, :2] - point[:2]) @ np.array(direction)
    assert along.min() == pytest.approx(0, abs=0.2) and along.max() == pytest.approx(6000, abs=0.2)
    across = (pos[:, :2] - point[:2]) @ np.array([-direction[1], direction[0]])
    assert across.min() == pytest.approx(-530, abs=1) and across.max() == pytest.approx(530, abs=1)


def test_turning_keeps_the_handedness_and_the_outward_faces():
    spec = spec_with(part={"axis": "+x"}, item={"attach": {"part": "tun", "end": "end"}})
    model = place_import(spec, spec.imports[0])["model"]
    pos = np.array(model["positions"]).reshape(-1, 3)
    tri = pos[np.array(model["indices"]).reshape(-1, 3)]
    normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    centre = tri.mean(axis=1)
    straight = (centre[:, 0] < 5000 + 2800) & (centre[:, 0] > 5000 + 100)         # in the first straight part
    # outward = away from the centre line (y, z of the tunnel axis)
    axis_point = np.array([0, 0, 525])
    away = np.einsum("ij,ij->i", normal[straight][:, 1:], (centre[straight] - axis_point)[:, 1:])
    assert np.all(away > 0)


def test_the_attach_points_in_the_payload_are_placed_too():
    spec = spec_with(part={"axis": "+x"}, item={"attach": {"part": "tun", "end": "end"}})
    attach = place_import(spec, spec.imports[0])["model"]["attach"]
    assert attach["start"]["point_mm"][:2] == pytest.approx([5000, 0], abs=0.2)
    assert attach["start"]["normal"] == pytest.approx([-1, 0, 0])
    assert attach["end"]["point_mm"][:2] == pytest.approx([11000, 0], abs=0.2)


def test_an_import_is_metal_unless_told_otherwise_and_the_payload_says_so():
    spec = spec_with()
    assert spec.imports[0].material == "metal"
    assert place_import(spec, spec.imports[0])["material"] == "metal"
    assert spec_with(item={"material": "brick"}).imports[0].material == "brick"


def test_the_bounds_of_the_model_include_the_import():
    model = build_model(spec_with())
    assert model["bounds"]["max"][1] == pytest.approx(11000, abs=1)
    assert len(model["imports"]) == 1 and model["imports"][0]["id"] == "metal"
    json.dumps(model)


def test_the_real_model_attaches_the_metal_tunnel_to_the_brick_tunnel():
    from tests.duct_studio.test_side_junction import MODEL
    model = build_model(load_spec(MODEL))
    metal = model["imports"][0]
    assert metal["id"] == "metal_tunnel" and metal["part"] == "tunnel" and metal["direction"] == [0, 1, 0]
    assert metal["material"] == "metal"
    assert metal["model"]["attach"]["start"]["point_mm"][1] == pytest.approx(12230, abs=0.2)
    assert model["bounds"]["max"][1] == pytest.approx(28010 + 680, abs=1)       # the far wall of the chimney, past the flue
    start = metal["origin_mm"]
    assert start[0] == 0 and start[2] == pytest.approx(525)


# ---------------------------------------------------------------- the routes

def test_the_shared_script_is_served(client):
    reply = client.get("/shared/tunnel_model.js")
    assert reply.status_code == 200 and b"buildTunnelModel" in reply.data and "javascript" in reply.mimetype


def test_other_shared_names_are_refused(client):
    assert client.get("/shared/viewer.js").status_code == 404
    assert client.get("/shared/..%2Fserver.py").status_code in (404, 400)


def test_the_real_model_carries_the_p1_and_p2_markers_in_model_coordinates():
    from tests.duct_studio.test_side_junction import MODEL
    taps = {t["name"]: t for t in build_model(load_spec(MODEL))["imports"][0]["model"]["taps"]}
    assert set(taps) == {"p1", "p2"}
    assert taps["p1"]["u_mm"] == pytest.approx(3177, abs=1) and taps["p2"]["u_mm"] == pytest.approx(3676, abs=1)
    assert taps["p1"]["point_mm"][1] == pytest.approx(12230 + 3177, abs=1)       # the metal duct starts at y = 12230
    assert taps["p2"]["point_mm"][1] - taps["p1"]["point_mm"][1] == pytest.approx(499.3, abs=1)    # the distance along the duct from the report
    assert len(taps["p1"]["ring"]) == 192 * 3
