"""The placement, wall, marker and report routes."""
import pytest
import trimesh

from scan_studio.server import create_app
from tests.scan_studio.conftest import write_scan

OUTER = 300 * 500


@pytest.fixture
def client(tmp_path):
    folder = write_scan(tmp_path / "solid", mesh=trimesh.creation.box(extents=(2.0, 0.5, 0.3)))
    return create_app(scan_dir=folder, out_dir=tmp_path / "out").test_client()


def test_info_carries_placement_wall_and_taps(client):
    info = client.get("/api/scan").get_json()
    assert info["wall_mm"] == 5 and info["rotate_deg"] == 0 and info["taps"] == {"p1": None, "p2": None}
    assert info["placement"][:4] == [1, 0, 0, 0] and len(info["placement"]) == 16 and info["centre_mm"] == [0, 0, 0]


def test_move_changes_the_placement_matrix_the_page_applies(client):
    info = client.post("/api/scan/move", json={"shift_mm": [10, 20, 30], "turn_deg": 0}).get_json()
    assert info["offset_mm"] == [10, 20, 30] and info["placement"][3::4][:3] == [10, 20, 30]   # row-major: translation column
    turned = client.post("/api/scan/move", json={"shift_mm": [0, 0, 0], "turn_deg": 90}).get_json()
    assert turned["rotate_deg"] == 90 and turned["centre_mm"] == [10, 20, 30]
    reset = client.post("/api/scan/placement", json={"offset_mm": [0, 0, 0], "rotate_deg": 0}).get_json()
    assert reset["offset_mm"] == [0, 0, 0] and reset["rotate_deg"] == 0


@pytest.mark.parametrize("url, body", [
    ("/api/scan/move", {"shift_mm": [1, 2]}),
    ("/api/scan/move", {"shift_mm": [0, 0, 0], "turn_deg": "x"}),
    ("/api/scan/move", None),
    ("/api/scan/placement", {"offset_mm": [1], "rotate_deg": 0}),
    ("/api/scan/wall", {"wall_mm": -2}),
    ("/api/scan/wall", {}),
])
def test_bad_placement_requests_are_rejected_and_change_nothing(client, url, body):
    before = client.get("/api/scan").get_json()
    response = client.post(url, json=body) if body is not None else client.post(url, data="not json")
    assert response.status_code == 400 and response.get_json()["error"]
    assert client.get("/api/scan").get_json() == before


def test_taps_are_saved_and_reported(client):
    assert client.put("/api/scan/taps", json={"p1": [0, 0, 250], "p2": [0, 0, -250]}).get_json() == {
        "p1": [0.0, 0.0, 250.0], "p2": [0.0, 0.0, -250.0]}
    assert client.get("/api/scan").get_json()["taps"]["p1"] == [0.0, 0.0, 250.0]
    report = client.get("/api/scan/taps/report?axis=x").get_json()
    assert report["taps"]["p1"]["outer_area_mm2"] == pytest.approx(OUTER, rel=1e-3)
    assert report["flow_area_ratio_p2_p1"] == pytest.approx(1.0, abs=1e-3)
    assert client.get("/api/scan/taps/report?axis=x&wall=0").get_json()["taps"]["p1"]["flow_area_mm2"] == pytest.approx(OUTER, rel=1e-3)
    csv = client.get("/api/scan/taps/report.csv?axis=x")
    assert csv.mimetype == "text/csv" and csv.data.decode().startswith("tap,x_mm") and "taps_report.csv" in csv.headers["Content-Disposition"]
    assert client.put("/api/scan/taps", json={}).get_json() == {"p1": None, "p2": None}     # a name left out is cleared


@pytest.mark.parametrize("body", [{"p1": [1, 2]}, {"p9": [1, 2, 3]}, {"p1": "x"}])
def test_bad_taps_are_rejected(client, body):
    assert client.put("/api/scan/taps", json=body).status_code == 400


def test_report_before_any_marker_is_not_an_error(client):
    report = client.get("/api/scan/taps/report").get_json()
    assert report["taps"] == {"p1": {"error": "not marked yet"}, "p2": {"error": "not marked yet"}}


def test_marker_off_the_scan_is_reported_not_raised(client):
    client.put("/api/scan/taps", json={"p1": [0, 9000, 0]})
    assert "not on the scan" in client.get("/api/scan/taps/report?axis=x").get_json()["taps"]["p1"]["error"]


def test_wall_route_changes_the_flow_area(client):
    client.put("/api/scan/taps", json={"p1": [0, 0, 250]})
    thin = client.get("/api/scan/taps/report?axis=x").get_json()["taps"]["p1"]["flow_area_mm2"]
    assert client.post("/api/scan/wall", json={"wall_mm": 20}).get_json()["wall_mm"] == 20
    thick = client.get("/api/scan/taps/report?axis=x").get_json()["taps"]["p1"]["flow_area_mm2"]
    assert thick < thin
