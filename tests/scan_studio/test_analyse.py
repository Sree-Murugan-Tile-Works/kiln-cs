"""Stage S1: the analysis reads a scan made from a known tunnel and finds the features that were put in."""
import numpy as np
import pytest
import trimesh

from scan_studio.analyse import analyse, analyse_profile, format_findings, profile, top_plate_findings
from scan_studio.scan import ScanError, load_scan
from scan_studio.server import create_app
from scan_studio.tunnel import build_tunnel, tunnel_mesh
from tests.scan_studio.conftest import write_scan
from tests.scan_studio.test_tunnel import RAW, spec

STEP = 20.0


def scan_of(tmp_path, tunnel_spec):
    """A scan file made from the tunnel's own shell (no strips), placed as the spec says, in glTF axes (Y up, metres)."""
    model = build_tunnel(tunnel_spec)
    local = np.array(model["positions"]).reshape(-1, 3)
    cx, y0, cz = tunnel_spec["axis_scan_xz"][0], tunnel_spec["start_scan_y"], tunnel_spec["axis_scan_xz"][1]
    model_mm = local + [cx, y0, cz]                                  # the scan's model frame
    file_m = np.column_stack([model_mm[:, 0], model_mm[:, 2], -model_mm[:, 1]]) / 1000.0
    mesh = trimesh.Trimesh(file_m, np.array(model["indices"]).reshape(-1, 3), process=False)
    return write_scan(tmp_path / "scan", "units: m\nup: y\n", mesh=mesh), model


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    tunnel_spec = spec(strips=None, access=None)
    folder, _ = scan_of(tmp_path_factory.mktemp("synthetic"), tunnel_spec)
    return {f["name"]: f for f in analyse(load_scan(folder), tunnel_spec, STEP)["findings"]}, analyse(load_scan(folder), tunnel_spec, STEP)


def found(result, prefix):
    return next(f for name, f in result[0].items() if name.startswith(prefix))


def test_the_outside_size_and_the_centre_line_are_read_back(result):
    assert found(result, "tunnel size from the area")["scan"] == pytest.approx(400, abs=2)
    assert found(result, "tunnel height")["scan"] == pytest.approx(400, abs=1)
    assert found(result, "centre line")["scan"] == pytest.approx([10, -30], abs=1)
    assert abs(found(result, "tunnel axis turned")["scan"]) < 0.1


def test_the_slot_gap_is_found_with_its_centre(result):
    assert found(result, "slot gap in the scan, from")["scan"] == pytest.approx(300, abs=STEP)
    assert found(result, "slot gap in the scan, to")["scan"] == pytest.approx(400, abs=STEP)
    assert found(result, "slot gap in the scan, centre")["difference"] == pytest.approx(0, abs=STEP)


def test_the_end_of_the_square_and_the_circles_are_found(result):
    assert found(result, "end of the square")["scan"] == pytest.approx(1000, abs=STEP)
    assert found(result, "big circle reached")["scan"] == pytest.approx(1300, abs=2 * STEP)
    assert found(result, "big circle diameter")["scan"] == pytest.approx(380, abs=3)


def test_the_throat_and_its_offset_are_found(result):
    assert found(result, "throat from")["scan"] == pytest.approx(1500, abs=2 * STEP)
    assert found(result, "throat to")["scan"] == pytest.approx(1700, abs=2 * STEP)
    assert found(result, "throat diameter")["scan"] == pytest.approx(200, abs=3)
    offset = found(result, "small circle centre")["scan"]
    assert offset == pytest.approx([10, -6], abs=1.5)


def test_the_step_back_lies_between_the_throat_and_the_square(result):
    first, last = found(result, "step back")["scan"]
    assert 1700 <= first < last <= 1800 + STEP


def test_the_slot_is_read_from_the_top_plate_as_an_empty_band(tmp_path):
    tunnel_spec = spec(strips=None, access=None, slot={"u_from": 300, "length": 100, "walls": ["top"]})
    folder, _ = scan_of(tmp_path, tunnel_spec)
    findings = {f["name"]: f for f in top_plate_findings(load_scan(folder), tunnel_spec)}
    assert findings["slot across the top plate, from (empty of surface)"]["scan"] == pytest.approx(300, abs=20)
    assert findings["slot across the top plate, to"]["scan"] == pytest.approx(400, abs=20)
    assert findings["slot across the top plate, centre"]["difference"] == pytest.approx(0, abs=10)


def test_a_circular_hole_without_a_dome_says_so(tmp_path):
    tunnel_spec = spec(strips=None, slot=None, access={"wall": "top", "shape": "circle", "u_centre": 2400, "across_centre": 0, "diameter": 160})
    folder, _ = scan_of(tmp_path, tunnel_spec)
    findings = {f["name"]: f for f in top_plate_findings(load_scan(folder), tunnel_spec)}
    assert findings["dome over the access hole"]["scan"] is None and "no raised part" in findings["dome over the access hole"]["note"]


def test_the_report_text_names_every_finding(result):
    text = format_findings(result[1])
    assert "slot gap" in text and "throat diameter" in text and "bumps on +x" in text


def test_a_bump_on_a_side_is_reported_with_its_extent():
    rows = [{"u": float(u), "area": 160000.0, "x0": -200.0, "x1": 200.0 + (80.0 if 1000 <= u <= 1200 else 0.0), "z0": -200.0, "z1": 200.0,
             "pieces": 1, "open": 0} for u in range(0, 3001, 20)]
    for row in rows:                                  # a throat so the finder has something to hold on to
        if 1900 <= row["u"] <= 2100:
            row["area"] = 30000.0
    tunnel_spec = spec(slot=None, strips=None, access=None, sections=[
        {"u": 0, "shape": "square"}, {"u": 1500, "shape": "square"}, {"u": 1800, "shape": "circle", "diameter": 380},
        {"u": 2000, "shape": "circle", "diameter": 200}, {"u": 2200, "shape": "circle", "diameter": 200}, {"u": 2300, "shape": "square"},
        {"u": 3000, "shape": "square"}])
    bumps = analyse_profile(rows, tunnel_spec, STEP)["bumps"]
    assert len(bumps["+x"]) == 1 and bumps["+x"][0]["u_from"] == 1000 and bumps["+x"][0]["max_extra_mm"] == pytest.approx(80, abs=1)
    assert bumps["-x"] == []


def test_profile_marks_a_cut_that_misses_the_scan(tmp_path):
    folder, _ = scan_of(tmp_path, spec(strips=None, access=None))
    rows = profile(load_scan(folder), -5000.0, 100.0, 50.0)        # far before the tunnel
    assert all(r["area"] == 0 and r["pieces"] == 0 for r in rows)


def test_a_scan_that_misses_the_tunnel_is_refused(tmp_path):
    folder, _ = scan_of(tmp_path, spec(strips=None, access=None))
    moved = spec(strips=None, access=None, start_scan_y=-9000)
    with pytest.raises(ScanError, match="no closed cross-section"):
        analyse(load_scan(folder), moved, STEP)


def test_a_scan_that_only_overlaps_the_tunnel_a_little_is_refused_not_crashed(tmp_path):
    folder = write_scan(tmp_path / "box", mesh=trimesh.creation.box(extents=(2.0, 0.5, 0.3)))
    with pytest.raises(ScanError, match="tunnel.yaml"):
        analyse(load_scan(folder), spec(strips=None, access=None, start_scan_y=-100), STEP)


def test_a_step_below_one_millimetre_is_refused(tmp_path):
    folder, _ = scan_of(tmp_path, spec(strips=None, access=None))
    with pytest.raises(ScanError, match="step_mm"):
        analyse(load_scan(folder), spec(strips=None, access=None), 0.5)


def test_the_analysis_route_saves_and_serves_the_result(tmp_path):
    tunnel_spec_path = tmp_path / "tunnel.yaml"
    import yaml
    tunnel_spec_path.write_text(yaml.safe_dump({**RAW, "strips": None, "access": None}), encoding="utf-8")
    folder, _ = scan_of(tmp_path, spec(strips=None, access=None))
    client = create_app(scan_dir=folder, out_dir=tmp_path / "out", tunnel_spec=tunnel_spec_path).test_client()
    reply = client.post("/api/scan/tunnel/analyse", json={"step_mm": 50})
    assert reply.status_code == 200 and "slot gap" in reply.get_json()["text"]
    saved = client.get("/api/scan/tunnel/analysis.json").get_json()
    assert saved["step_mm"] == 50 and saved["findings"]
