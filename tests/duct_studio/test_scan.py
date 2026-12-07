"""The scanned duct section: loading and placement, cross-section areas, point clouds, API and the page panel.

The tests build their own scan: a hollow box duct (outer 2.0 x 0.5 x 0.3 m in glTF axes, Y up, so in Duct Studio
millimetres it is 2000 long in X, 300 wide in Y and 500 high in Z; the hole is 1.9 x 0.4 x 0.2 m).
The owner's real scan never enters the tests."""
import struct

import numpy as np
import pytest
import trimesh

from duct_studio.pointcloud import cloud_bytes, sample_points, save_cloud
from duct_studio.scan import ScanError, load_scan, load_scan_config, section, to_glb

from tests.duct_studio.conftest import make_app, open_page, serve

OUTER_AREA_MM2 = 300 * 500
HOLE_AREA_MM2 = 200 * 400
WALL_AREA_MM2 = OUTER_AREA_MM2 - HOLE_AREA_MM2


def hollow_box() -> trimesh.Trimesh:
    outer = trimesh.creation.box(extents=(2.0, 0.5, 0.3))
    inner = trimesh.creation.box(extents=(1.9, 0.4, 0.2))
    inner.invert()   # faces point into the hole, so the section reads as a wall with a hole
    return trimesh.util.concatenate([outer, inner])


def write_scan(folder, yaml_text=None, mesh=None, name="duct.glb"):
    folder.mkdir(parents=True, exist_ok=True)
    (mesh or hollow_box()).export(str(folder / name))
    if yaml_text is not None:
        (folder / "scan.yaml").write_text(yaml_text, encoding="utf-8")
    return folder


@pytest.fixture
def scan_dir(tmp_path):
    return write_scan(tmp_path / "scan_files")


# ---- config and loading ----

def test_empty_folder_has_no_scan(tmp_path):
    (tmp_path / "empty").mkdir()
    assert load_scan(tmp_path / "empty") is None


def test_defaults_are_metres_y_up_no_offset(tmp_path):
    (tmp_path / "e").mkdir()
    assert load_scan_config(tmp_path / "e") == {"file": None, "units": "m", "up": "y", "offset_mm": [0.0, 0.0, 0.0]}


@pytest.mark.parametrize("text, message", [
    ("units: feet", "units"),
    ("up: x", "up"),
    ("offset_mm: [1, 2]", "offset_mm"),
    ("offset_mm: [1, 2, a]", "offset_mm"),
    ("colour: red", "unknown keys"),
    ("- a list", "key: value"),
    ("file: [", "scan.yaml"),
])
def test_bad_scan_yaml_is_reported(tmp_path, text, message):
    (tmp_path / "scan.yaml").write_text(text, encoding="utf-8")
    with pytest.raises(ScanError, match=message):
        load_scan_config(tmp_path)


def test_named_file_must_exist_and_stay_in_the_folder(scan_dir):
    (scan_dir / "scan.yaml").write_text("file: missing.glb", encoding="utf-8")
    with pytest.raises(ScanError, match="not found"):
        load_scan(scan_dir)
    (scan_dir / "scan.yaml").write_text("file: ../duct.glb", encoding="utf-8")
    with pytest.raises(ScanError, match="inside the scan folder"):
        load_scan(scan_dir)


def test_unreadable_file_and_point_only_file_are_reported(tmp_path):
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "duct.glb").write_bytes(b"not a glb")
    with pytest.raises(ScanError, match="cannot read"):
        load_scan(bad)
    cloud = tmp_path / "cloud"
    cloud.mkdir()
    (cloud / "points.ply").write_bytes(trimesh.PointCloud(np.random.default_rng(0).random((20, 3))).export(file_type="ply"))
    with pytest.raises(ScanError, match="no triangle mesh"):
        load_scan(cloud)


def test_glb_is_converted_to_millimetres_z_up(scan_dir):
    scan = load_scan(scan_dir)
    (x0, y0, z0), (x1, y1, z1) = scan.bounds_mm
    assert (x1 - x0, y1 - y0, z1 - z0) == pytest.approx((2000, 300, 500), abs=0.2)
    assert (x0, y0, z0) == pytest.approx((-1000, -150, -250), abs=0.2)


def test_units_up_and_offset_from_scan_yaml(tmp_path):
    box = trimesh.creation.box(extents=(200, 30, 50))   # centimetres, Z up: 200 long, 30 wide, 50 high
    folder = write_scan(tmp_path / "s", "units: cm\nup: z\noffset_mm: [100, 0, 1000]", mesh=box)
    (x0, y0, z0), (x1, y1, z1) = load_scan(folder).bounds_mm
    assert (x1 - x0, y1 - y0, z1 - z0) == pytest.approx((2000, 300, 500), abs=0.2)
    assert (x0 + x1) / 2 == pytest.approx(100, abs=0.2) and (z0 + z1) / 2 == pytest.approx(1000, abs=0.2)


def test_the_scan_is_reloaded_when_the_file_changes(tmp_path):
    folder = write_scan(tmp_path / "s", mesh=trimesh.creation.box(extents=(1, 1, 1)))
    assert load_scan(folder).bounds_mm[1][0] == pytest.approx(500, abs=0.2)
    write_scan(folder, mesh=trimesh.creation.box(extents=(2, 1, 1)))
    assert load_scan(folder).bounds_mm[1][0] == pytest.approx(1000, abs=0.2)


# ---- cross-sections ----

def test_section_across_the_duct_is_the_wall_area_with_a_hole(scan_dir):
    result = section(load_scan(scan_dir), "x", 0)
    assert result["area_mm2"] == pytest.approx(WALL_AREA_MM2, rel=1e-4)
    assert len(result["shapes"]) == 1 and len(result["shapes"][0]["holes"]) == 1
    assert result["open_paths"] == 0
    assert result["equivalent_diameter_mm"] == pytest.approx(2 * np.sqrt(WALL_AREA_MM2 / np.pi), rel=1e-3)
    assert {round(p[0]) for p in result["shapes"][0]["outline"]} == {0}   # every outline point lies on the cut plane


def test_section_of_a_solid_box_is_its_full_area(tmp_path):
    folder = write_scan(tmp_path / "s", mesh=trimesh.creation.box(extents=(2.0, 0.5, 0.3)))
    assert section(load_scan(folder), "x", 500)["area_mm2"] == pytest.approx(OUTER_AREA_MM2, rel=1e-4)


def test_section_along_the_duct(scan_dir):
    scan = load_scan(scan_dir)
    assert section(scan, "y", 0)["area_mm2"] == pytest.approx(2000 * 500 - 1900 * 400, rel=1e-4)   # through the hole
    assert section(scan, "z", 0)["area_mm2"] == pytest.approx(2000 * 300 - 1900 * 200, rel=1e-4)


def test_section_outside_the_scan_is_empty(scan_dir):
    result = section(load_scan(scan_dir), "x", 5000)
    assert result["shapes"] == [] and result["area_mm2"] == 0 and "equivalent_diameter_mm" not in result


def test_section_input_is_checked(scan_dir):
    scan = load_scan(scan_dir)
    with pytest.raises(ScanError, match="axis"):
        section(scan, "w", 0)
    with pytest.raises(ScanError, match="finite"):
        section(scan, "x", float("nan"))


def test_open_surface_is_reported_as_a_gap(tmp_path):
    box = trimesh.creation.box(extents=(2.0, 0.5, 0.3))
    side_triangle = int(np.argmax(box.face_normals[:, 1] > 0.9))   # a triangle of a long side wall: the cut crosses it
    box.update_faces(np.arange(len(box.faces)) != side_triangle)
    result = section(load_scan(write_scan(tmp_path / "s", mesh=box)), "x", 0)
    assert result["open_paths"] >= 1 and result["area_mm2"] == 0 and result["shapes"] == []


# ---- GLB export ----

def test_glb_export_has_the_scan_in_metres(scan_dir):
    scan = load_scan(scan_dir)
    data = to_glb(scan)
    assert data[:4] == b"glTF" and to_glb(scan) is data   # cached for the same scan
    back = trimesh.load(trimesh.util.wrap_as_stream(data), file_type="glb", force="scene")
    assert back.bounds[1][0] - back.bounds[0][0] == pytest.approx(2.0, abs=1e-3)


# ---- point clouds ----

def test_sample_points_lie_on_the_surface_and_count_matches(scan_dir):
    scan = load_scan(scan_dir)
    points, normals, colors = sample_points(scan.meshes, 5000, seed=1)
    assert points.shape == (5000, 3) and normals.shape == (5000, 3)
    assert np.all(colors == colors[0])   # an untextured scan gets one flat default colour, not a pattern
    on_x_face = np.isclose(np.abs(points[:, 0]), 1000, atol=0.5)
    on_other_face = np.isclose(np.abs(points[:, 1]), 150, atol=0.5) | np.isclose(np.abs(points[:, 2]), 250, atol=0.5)
    on_hole = (np.abs(points[:, 1]) <= 100.5) & (np.abs(points[:, 2]) <= 200.5) & (np.abs(points[:, 0]) <= 950.5)
    assert np.all(on_x_face | on_other_face | on_hole)


def test_sample_points_are_repeatable_and_input_is_checked(scan_dir):
    meshes = load_scan(scan_dir).meshes
    assert np.array_equal(sample_points(meshes, 100, seed=3)[0], sample_points(meshes, 100, seed=3)[0])
    assert not np.array_equal(sample_points(meshes, 100, seed=3)[0], sample_points(meshes, 100, seed=4)[0])
    with pytest.raises(ValueError, match="count"):
        sample_points(meshes, 0)


def test_textured_mesh_gives_colours(tmp_path):
    box = trimesh.creation.box(extents=(1, 1, 1))
    box.visual = trimesh.visual.ColorVisuals(box, face_colors=[200, 40, 40, 255])
    folder = write_scan(tmp_path / "s", mesh=box)
    _, _, colors = sample_points(load_scan(folder).meshes, 200)
    assert colors is not None and colors.shape == (200, 3) and colors.dtype == np.uint8


def test_las_file_has_a_valid_header_and_the_points(scan_dir):
    points = sample_points(load_scan(scan_dir).meshes, 1000)[0]
    data = cloud_bytes("las", points)
    assert data[:4] == b"LASF"
    header_size, offset = struct.unpack_from("<HI", data, 94)
    assert header_size == 227 and offset == 227
    assert struct.unpack_from("<I", data, 107)[0] == 1000          # number of point records
    assert len(data) == 227 + 1000 * 20                            # format 0: 20 bytes per point
    assert len(cloud_bytes("las", points, np.zeros((1000, 3), np.uint8))) == 227 + 1000 * 26   # format 2 with colour
    scale, _, _, x_offset = struct.unpack_from("<4d", data, 131)
    first_x = x_offset + struct.unpack_from("<i", data, 227)[0] * scale
    assert first_x == pytest.approx(points[0, 0], abs=0.001)


def test_pts_xyz_and_ply_round_trip(scan_dir, tmp_path):
    points = sample_points(load_scan(scan_dir).meshes, 50)[0]
    pts = cloud_bytes("pts", points).decode().splitlines()
    assert pts[0] == "50" and len(pts) == 51 and len(pts[1].split()) == 7
    assert len(cloud_bytes("xyz", points).decode().splitlines()) == 50
    save_cloud(tmp_path / "cloud.ply", points)
    loaded = trimesh.load(str(tmp_path / "cloud.ply"))
    assert np.allclose(np.asarray(loaded.vertices), points, atol=1e-3)
    with pytest.raises(ValueError, match="format"):
        cloud_bytes("dxf", points)


# ---- API ----

def scan_client(tmp_path, scan_dir=None):
    app = make_app(tmp_path, sample=True)
    if scan_dir is not None:
        app.config["SCAN_DIR"] = scan_dir
    return app.test_client()


def test_api_without_a_scan(tmp_path):
    client = scan_client(tmp_path)
    assert client.get("/api/scan").get_json() == {"available": False}
    for url in ("/api/scan/mesh.glb", "/api/scan/points.ply", "/api/scan/section?at=0"):
        assert client.get(url).status_code == 404


def test_api_info_mesh_points_and_section(tmp_path, scan_dir):
    client = scan_client(tmp_path, scan_dir)
    info = client.get("/api/scan").get_json()
    assert info["available"] and info["file"] == "duct.glb" and info["triangles"] == 24 and info["version"]
    glb = client.get("/api/scan/mesh.glb")
    assert glb.data[:4] == b"glTF" and glb.headers["ETag"]
    assert client.get("/api/scan/mesh.glb", headers={"If-None-Match": glb.headers["ETag"]}).status_code == 304
    las = client.get("/api/scan/points.las?n=500&download=1")
    assert las.data[:4] == b"LASF" and "duct_cloud.las" in las.headers["Content-Disposition"]
    assert client.get("/api/scan/points.ply?n=500").data.startswith(b"ply")
    cut = client.get("/api/scan/section?axis=x&at=0").get_json()
    assert cut["area_mm2"] == pytest.approx(WALL_AREA_MM2, rel=1e-4)


@pytest.mark.parametrize("url, status", [
    ("/api/scan/section?axis=x", 400),
    ("/api/scan/section?axis=q&at=0", 400),
    ("/api/scan/section?axis=x&at=nan", 400),
    ("/api/scan/points.ply?n=0", 400),
    ("/api/scan/points.ply?n=99999999", 400),
    ("/api/scan/points.dxf", 404),
])
def test_api_rejects_bad_requests(tmp_path, scan_dir, url, status):
    assert scan_client(tmp_path, scan_dir).get(url).status_code == status


def test_api_reports_a_broken_scan_yaml(tmp_path, scan_dir):
    (scan_dir / "scan.yaml").write_text("units: feet", encoding="utf-8")
    client = scan_client(tmp_path, scan_dir)
    response = client.get("/api/scan")
    assert response.status_code == 422 and "units" in response.get_json()["error"]
    assert client.get("/api/scan/section?at=0").status_code == 422


# ---- the page ----

@pytest.fixture
def scan_page(browser, tmp_path, scan_dir):
    app = make_app(tmp_path, sample=True)
    app.config["SCAN_DIR"] = scan_dir
    server = serve(app)
    context, pg, errors = open_page(browser, app)
    pg.wait_for_function("window.duct.scan.mesh !== null", timeout=20000)
    yield pg
    context.close()
    server.shutdown()
    assert not errors, f"JavaScript errors: {errors}"


def test_page_shows_the_scan_and_measures_a_cut(scan_page):
    pg = scan_page
    assert "triangles" in pg.inner_text("#scan-status")
    assert pg.is_visible("#scan-controls")
    pg.select_option("#scan-axis", "x")
    pg.fill("#scan-pos", "0")
    pg.click("#scan-cut")
    pg.wait_for_function("document.body.dataset.scanCut === 'x:0:%d'" % WALL_AREA_MM2)
    assert "0.0700 m²" in pg.inner_text("#scan-result")
    assert pg.evaluate("window.duct.scan.outlines.children.length") == 2   # the outline and the hole


def test_page_point_cloud_and_pick(scan_page):
    pg = scan_page
    pg.fill("#scan-count", "2000")
    pg.check("#scan-points")
    pg.wait_for_function("window.duct.scan.points !== null")
    assert pg.evaluate("window.duct.scan.points.geometry.getAttribute('position').count") == 2000
    assert pg.get_attribute("#scan-download", "href").startswith("/api/scan/points.las?n=2000")
    pg.click("#scan-clear")
    assert pg.evaluate("window.duct.scan.outlines.children.length") == 0


def test_page_pick_puts_the_cut_where_the_scan_is_clicked(scan_page):
    pg = scan_page
    pg.click("#scan-focus")
    pg.select_option("#scan-axis", "x")
    point = pg.evaluate("window.duct.screenPoint('main', [300, 0, 250])")   # on the top of the duct, 300 mm along X
    assert pg.evaluate("window.duct.scan.pickAt(%f, %f)" % (point["x"], point["y"])) is True
    assert abs(float(pg.input_value("#scan-pos")) - 300) < 25
    pg.wait_for_function("document.body.dataset.scanCut?.startsWith('x:')")
    assert pg.evaluate("window.duct.scan.pickAt(5, 5)") is False   # a click on empty background changes nothing


def test_page_without_a_scan_hides_the_controls(page):
    assert page.is_hidden("#scan-controls")
    assert "No scan" in page.inner_text("#scan-status")
