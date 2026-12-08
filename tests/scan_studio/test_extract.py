"""The extracted model: stations with fitted outlines, the saved JSON, and the API around it."""
import json

import numpy as np
import pytest
import trimesh

from scan_studio.extract import RING_POINTS, extract_model
from scan_studio.scan import ScanError, load_scan, save_taps
from scan_studio.server import create_app
from tests.scan_studio.conftest import write_scan


def prism(outline, length):
    """A closed duct: the 2D outline (convex) swept along Z from 0 to `length` (no triangulation library needed)."""
    points = [(x, y, z) for x, y in outline for z in (0.0, length)]
    return trimesh.convex.convex_hull(np.array(points, float))


circle = [(0.2 * np.cos(a), 0.2 * np.sin(a)) for a in np.linspace(0, 2 * np.pi, 96, endpoint=False)]   # radius 0.2 m


def model_of(folder, axis="x", **kwargs):
    return extract_model(load_scan(folder), folder, axis, **kwargs)


@pytest.fixture
def solid(tmp_path):
    return write_scan(tmp_path / "solid", mesh=trimesh.creation.box(extents=(2.0, 0.5, 0.3)))


def test_rectangular_duct_is_fitted_to_a_rectangle(solid):
    model = model_of(solid, step_mm=250)
    assert model["length_mm"] == pytest.approx(2000, abs=0.2) and model["axis"] == [1.0, 0.0, 0.0]
    inside = [s for s in model["stations"] if abs(s["s_mm"]) < 900]          # the end caps are not a cross-section
    assert len(inside) >= 6
    for station in inside:
        assert station["kind"] == "rectangle"
        assert (station["width_mm"], station["height_mm"]) == pytest.approx((500, 300), abs=0.2)
        assert station["outer_area_mm2"] == pytest.approx(150_000, rel=1e-3)
        assert station["flow_area_mm2"] == pytest.approx(290 * 490, rel=1e-3)
        assert len(station["ring"]) == RING_POINTS


def test_round_duct_is_fitted_to_a_circle(tmp_path):
    folder = write_scan(tmp_path / "round", "up: z", mesh=prism(circle, 1.0))
    model = model_of(folder, axis="z", step_mm=250)
    station = next(s for s in model["stations"] if abs(s["s_mm"]) < 100)
    assert station["kind"] == "circle" and station["diameter_mm"] == pytest.approx(400, abs=2)
    assert station["outer_area_mm2"] == pytest.approx(np.pi * 200**2, rel=5e-3)
    assert station["flow_area_mm2"] == pytest.approx(np.pi * 195**2, rel=1e-2)


def test_flow_area_is_never_bigger_than_the_outer_area(tmp_path):
    # a 24-sided duct: its bounding circle is bigger than the outline, which once made the flow area exceed the outer
    folder = write_scan(tmp_path / "round", "up: z", mesh=prism([(0.2 * np.cos(a), 0.2 * np.sin(a)) for a in np.linspace(0, 2 * np.pi, 24, endpoint=False)], 1.0))
    for station in model_of(folder, axis="z", step_mm=250)["stations"]:
        assert station["flow_area_mm2"] < station["outer_area_mm2"]


def test_other_shapes_are_kept_as_simplified_outlines(tmp_path):
    folder = write_scan(tmp_path / "tri", "up: z\nunits: mm", mesh=prism([(0, 0), (800, 0), (0, 600)], 2000))   # a triangular duct, mm
    station = next(s for s in model_of(folder, axis="z", step_mm=500)["stations"] if 400 < s["s_mm"] < 1600)
    assert station["kind"] == "polygon" and station["outer_area_mm2"] == pytest.approx(240_000, rel=2e-3)


def test_all_rings_have_the_same_size_lie_on_their_plane_and_run_the_same_way(solid):
    model = model_of(solid, step_mm=250)
    normal = np.array(model["axis"])
    senses = []
    for station in (s for s in model["stations"] if abs(s["s_mm"]) < 900):
        ring = np.array(station["ring"])
        assert ring.shape == (RING_POINTS, 3)
        assert np.allclose(ring @ normal, station["s_mm"], atol=0.2)
        senses.append(np.sign(np.sum(np.cross(ring, np.roll(ring, -1, axis=0)), axis=0) @ normal))
    assert set(senses) == {1.0}                                              # none flipped: the loft is not twisted


def test_taps_are_placed_along_the_duct(solid):
    save_taps(solid, {"p1": [-400, 0, 250], "p2": None})
    taps = model_of(solid)["taps"]
    assert taps["p1"] == {"point_mm": [-400, 0, 250], "s_mm": pytest.approx(-400)} and taps["p2"] is None


def test_gaps_are_listed_not_hidden(tmp_path):
    box = trimesh.creation.box(extents=(2.0, 0.5, 0.3))
    side_triangle = int(np.argmax(box.face_normals[:, 1] > 0.9))
    box.update_faces(np.arange(len(box.faces)) != side_triangle)
    with pytest.raises(ScanError, match="gaps"):
        model_of(write_scan(tmp_path / "gap", mesh=box), step_mm=250)


@pytest.mark.parametrize("step", [0, 0.5, 1, 5000])
def test_step_is_checked(solid, step):
    with pytest.raises(ScanError):
        model_of(solid, step_mm=step)


def test_api_extracts_saves_and_serves_the_model(tmp_path, solid):
    client = create_app(scan_dir=solid, out_dir=tmp_path / "out").test_client()
    assert client.get("/api/scan/model.json").status_code == 404
    response = client.post("/api/scan/extract", json={"axis": "x", "step_mm": 250})
    assert response.status_code == 200 and response.get_json()["stations"]
    saved = json.loads((tmp_path / "out" / "scan_model.json").read_text(encoding="utf-8"))
    assert saved == response.get_json()
    download = client.get("/api/scan/model.json?download=1")
    assert download.get_json() == saved and "scan_model.json" in download.headers["Content-Disposition"]
    assert client.post("/api/scan/extract", json={"axis": "x", "step_mm": 0}).status_code == 400
