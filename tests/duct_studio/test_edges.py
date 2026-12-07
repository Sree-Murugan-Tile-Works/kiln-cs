"""Plan 3, stage E1: edges (where two faces meet) found from the mesh."""
import numpy as np
import pytest

from duct_studio.geometry import build_model
from duct_studio.spec import parse_spec

TRACK = {"id": "t", "kind": "rect_tube", "material": "brick", "origin": [0, 0, 0], "axis": "-z",
         "length": 2442, "inside": [1475, 830], "wall": 150}
OPENING = {"id": "o1", "part": "t", "wall": "+y", "width": 830, "height_inner": 950, "height_outer": 930}
ROUND = {"id": "r", "kind": "round_tube", "material": "metal", "origin": [0, 0, 0], "axis": "+x",
         "length": 1000, "od": 500, "wall": 10}


def edges_of(*parts, openings=()):
    return build_model(parse_spec({"floor_z": -2442, "parts": list(parts), "openings": list(openings)}))["parts"][0]["edges"]


def by_id(edges):
    return {e["id"]: e for e in edges}


def test_hollow_rect_tube_has_24_edges_with_the_right_lengths():
    edges = edges_of(TRACK)
    assert len(edges) == 24
    found = by_id(edges)
    assert found["t/edge:inner_+x~inner_+y"]["length_mm"] == 2442             # a vertical inside corner
    assert found["t/edge:end_start~inner_+y"]["length_mm"] == 1475           # the inside width at the top
    assert found["t/edge:end_start~inner_-x"]["length_mm"] == 830
    assert found["t/edge:end_end~outer_-y"]["length_mm"] == 1775
    assert all(e["kind"] == "line" for e in edges)


def test_ids_are_unique_sorted_and_name_the_two_faces():
    for edges in (edges_of(TRACK), edges_of(TRACK, openings=[OPENING]), edges_of(ROUND)):
        ids = [e["id"] for e in edges]
        assert len(ids) == len(set(ids))
        for e in edges:
            a, b = (f.split("/")[1] for f in e["faces"])
            assert a < b and e["id"].startswith(f"{e['faces'][0].split('/')[0]}/edge:{a}~{b}")


def test_round_tube_edges_are_four_circles_with_true_diameters():
    edges = edges_of(ROUND)
    assert len(edges) == 4 and all(e["kind"] == "circle" for e in edges)
    outer, inner = by_id(edges)["r/edge:end_start~outer"], by_id(edges)["r/edge:end_start~inner"]
    assert outer["diameter_mm"] == pytest.approx(500, abs=0.05) and inner["diameter_mm"] == pytest.approx(480, abs=0.05)
    assert outer["length_mm"] == pytest.approx(np.pi * 500, abs=0.2)


def test_opening_adds_its_edges_and_splits_the_bottom_edges_around_the_notch():
    found = by_id(edges_of(TRACK, openings=[OPENING]))
    assert len(found) == 36
    assert found["t/edge:inner_+y~opening_o1_top"]["length_mm"] == 830        # width of the hole on the inside face
    assert found["t/edge:inner_+y~opening_o1_left"]["length_mm"] == 950       # height inside
    assert found["t/edge:opening_o1_left~outer_+y"]["length_mm"] == 930       # height outside
    assert found["t/edge:opening_o1_left~opening_o1_top"]["length_mm"] == pytest.approx(151.33, abs=0.01)   # sloping top edge
    assert found["t/edge:end_end~opening_o1_left"]["length_mm"] == 150
    # the bottom edge of the wall is cut in two by the notch: two edges with the same pair of faces
    assert found["t/edge:end_end~inner_+y"]["length_mm"] == pytest.approx(322.5)
    assert found["t/edge:end_end~inner_+y#2"]["length_mm"] == pytest.approx(322.5)
    assert found["t/edge:inner_+y~inner_-x"]["length_mm"] == 2442             # a corner next to the hole is untouched


def test_every_edge_has_its_end_points_and_they_match_its_length_for_lines():
    for e in edges_of(TRACK, openings=[OPENING]):
        p0, p1 = np.array(e["p0"]), np.array(e["p1"])
        assert np.linalg.norm(p1 - p0) == pytest.approx(e["length_mm"], abs=0.02)
        assert e["points"] == [e["p0"], e["p1"]]


def test_every_edge_end_lies_on_both_of_its_faces_corners():
    """Each edge end point is a vertex of the mesh and both faces have it: a cheap check that edges are real."""
    model = build_model(parse_spec({"floor_z": -2442, "parts": [TRACK], "openings": [OPENING]}))["parts"][0]
    positions = np.round(np.array(model["positions"]).reshape(-1, 3), 2)
    tri_face = np.array(model["tri_face"])
    indices = np.array(model["indices"]).reshape(-1, 3)
    names = [f["name"] for f in model["faces"]]
    for e in model["edges"]:
        for face in e["faces"]:
            rows = indices[tri_face == names.index(face.split("/")[1])].ravel()
            vertices = {tuple(p) for p in positions[rows]}
            assert tuple(np.round(e["p0"], 2)) in vertices and tuple(np.round(e["p1"], 2)) in vertices


def test_empty_model_and_solid_parts_work():
    assert build_model(parse_spec({"parts": []}))["parts"] == []
    solid = edges_of({k: v for k, v in TRACK.items() if k != "inside"} | {"wall": 0, "size": [1000, 500]})
    assert len(solid) == 12 and sorted({e["length_mm"] for e in solid}) == [500, 1000, 2442]
