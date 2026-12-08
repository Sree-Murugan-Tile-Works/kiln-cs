"""The Scan Studio page in a real Chrome: mark P1 and P2 by clicking, move the scan, extract the model."""
import trimesh
import pytest

from scan_studio.server import create_app
from tests.scan_studio.conftest import open_page, serve, write_scan

TOP_CENTRE = [0, 0, 250]       # on the top face of the test duct (model mm)
TOP_NEAR_END = [600, 0, 250]


@pytest.fixture
def studio(browser, tmp_path):
    folder = write_scan(tmp_path / "solid", mesh=trimesh.creation.box(extents=(2.0, 0.5, 0.3)))
    app = create_app(scan_dir=folder, out_dir=tmp_path / "out")
    server = serve(app)
    context, pg, errors = open_page(browser, app)
    pg.click("#view-top")
    pg.select_option("#tap-axis", "x")
    yield pg, folder
    context.close()
    server.shutdown()
    assert not errors, f"JavaScript errors: {errors}"


def screen(pg, point):
    """Client pixel position of a model point (mm) in the 3D view."""
    return pg.evaluate("""(p) => { const { viewer, THREE } = window.scanStudio;
        const v = new THREE.Vector3(...p).project(viewer.camera);
        const r = viewer.renderer.domElement.getBoundingClientRect();
        return { x: r.left + (v.x * 0.5 + 0.5) * r.width, y: r.top + (-v.y * 0.5 + 0.5) * r.height }; }""", point)


def click_at(pg, point):
    xy = screen(pg, point)
    pg.mouse.click(xy["x"], xy["y"])


def test_page_shows_the_scan(studio):
    pg, _ = studio
    assert "triangles" in pg.inner_text("#status") and pg.is_visible("#controls")
    assert pg.evaluate("window.scanStudio.viewer.mesh !== null")


def test_mark_p1_and_p2_by_clicking_and_read_their_areas(studio):
    pg, folder = studio
    pg.click("#mark-p1")
    assert "Click the scan where P1 is" in pg.inner_text("#hint")
    click_at(pg, TOP_CENTRE)
    pg.wait_for_function("document.body.dataset.tapAreas?.split(',')[0] !== 'none' && document.body.dataset.tapAreas")
    pg.click("#mark-p2")
    click_at(pg, TOP_NEAR_END)
    pg.wait_for_function("document.body.dataset.tapAreas && !document.body.dataset.tapAreas.includes('none')")
    areas = [float(v) for v in pg.evaluate("document.body.dataset.tapAreas").split(",")]
    assert areas == pytest.approx([290 * 490] * 2, rel=5e-3)           # flow area: 5 mm off every side
    text = pg.inner_text("#tap-result")
    assert "P1 at" in text and "P2 at" in text and "flow area P2 / P1 = 1" in text
    assert "mm along the cut direction" in text
    taps = pg.evaluate("window.scanStudio.state.taps")
    assert abs(taps["p1"][2] - 250) < 1 and abs(taps["p2"][0] - 600) < 15
    assert "p1:" in (folder / "taps.yaml").read_text(encoding="utf-8")   # saved on the server
    assert pg.evaluate("window.scanStudio.viewer.markers.children.length") == 4   # two spheres, two labels
    assert pg.evaluate("window.scanStudio.viewer.outlines.children.length") == 2  # one outline per tap
    assert "taps_report.csv" in pg.evaluate("document.getElementById('report-csv').href") or \
        pg.get_attribute("#report-csv", "href").startswith("/api/scan/taps/report.csv?axis=x")


def test_a_click_off_the_scan_marks_nothing(studio):
    pg, _ = studio
    pg.click("#mark-p1")
    pg.mouse.click(5, 5)
    assert pg.evaluate("window.scanStudio.state.taps.p1") is None
    assert pg.evaluate("window.scanStudio.viewer.pickMode") == "p1"      # still waiting for a click on the scan


def test_clear_removes_the_markers(studio):
    pg, folder = studio
    pg.click("#mark-p1")
    click_at(pg, TOP_CENTRE)
    pg.wait_for_function("document.body.dataset.tapAreas")
    pg.click("#clear-taps")
    pg.wait_for_function("window.scanStudio.viewer.markers.children.length === 0")   # after the server has saved the clear
    assert pg.evaluate("window.scanStudio.viewer.markers.children.length") == 0
    assert "Mark P1 and P2" in pg.inner_text("#tap-result")


def test_nudge_buttons_move_the_scan_and_the_matrix_follows(studio):
    pg, folder = studio
    pg.select_option("#step", "100")
    pg.click("[data-nudge='1,0,0']")
    pg.wait_for_function("document.body.dataset.placement === '100,0,0:0'")
    assert pg.evaluate("window.scanStudio.viewer.mover.matrix.elements[12]") == pytest.approx(100)
    assert "offset 100.0, 0.0, 0.0" in pg.inner_text("#placement")
    pg.fill("#turn-deg", "90")
    pg.click("#turn-left")
    pg.wait_for_function("document.body.dataset.placement?.endsWith(':90')")
    pg.click("#reset-placement")
    pg.wait_for_function("document.body.dataset.placement === '0,0,0:0'")


def test_dragging_the_scan_in_move_mode_saves_the_new_place(studio):
    pg, folder = studio
    pg.click("#move-mode")
    start = screen(pg, [0, 0, 250])
    pg.mouse.move(start["x"], start["y"])
    pg.mouse.down()
    pg.mouse.move(start["x"] + 60, start["y"], steps=5)
    pg.mouse.up()
    pg.wait_for_function("document.body.dataset.placement && document.body.dataset.placement !== '0,0,0:0'")
    x_offset = float(pg.evaluate("document.body.dataset.placement").split(",")[0])
    assert x_offset > 20                                                  # moved to the right in the top view
    assert "offset_mm" in (folder / "scan.yaml").read_text(encoding="utf-8")


def test_moving_the_scan_remeasures_the_taps(studio):
    pg, _ = studio
    pg.click("#mark-p1")
    click_at(pg, TOP_CENTRE)
    pg.wait_for_function("document.body.dataset.tapAreas")
    pg.click("[data-nudge='0,0,1']")                                      # up 10 mm: the marker is now below the top face
    pg.wait_for_function("document.body.dataset.placement === '0,0,10:0'")
    pg.wait_for_function("document.getElementById('tap-result').textContent.includes('P1 at')")   # measured again


def test_extract_model_draws_the_loft(studio):
    pg, _ = studio
    pg.fill("#step-mm", "250")
    pg.click("#extract")
    pg.wait_for_function("document.body.dataset.modelStations")
    assert int(pg.evaluate("document.body.dataset.modelStations")) >= 6
    assert "rectangle" in pg.inner_text("#model-result")
    assert pg.evaluate("window.scanStudio.viewer.model !== null")
    pg.uncheck("#show-model")
    assert pg.evaluate("window.scanStudio.viewer.model.visible") is False


def test_tunnel_model_is_drawn_over_the_scan_and_can_be_hidden(studio):
    pg, _ = studio
    pg.click("#tunnel-show")
    pg.wait_for_function("document.body.dataset.tunnelRings")
    assert int(pg.evaluate("document.body.dataset.tunnelRings")) > 10
    text = pg.inner_text("#tunnel-result")
    assert "1060 mm square" in text and "slot" in text and "access opening" in text
    assert pg.evaluate("window.scanStudio.viewer.tunnel.children.length") >= 4     # shell, strips, two end lines
    frame = pg.evaluate("window.scanStudio.viewer.tunnel.userData.frameInScan")
    assert pg.evaluate("window.scanStudio.viewer.tunnel.position.toArray()") == frame
    assert pg.evaluate("window.scanStudio.viewer.tunnel.userData.attach.start.normal") == [0, -1, 0]
    pg.uncheck("#show-tunnel")
    assert pg.evaluate("window.scanStudio.viewer.tunnel.visible") is False


def test_analysing_a_scan_that_is_not_the_tunnel_says_so(studio):
    pg, _ = studio
    pg.click("#tunnel-analyse")
    pg.wait_for_function("document.body.dataset.tunnelAnalysed")
    assert "tunnel.yaml" in pg.inner_text("#tunnel-result")


def test_single_cut_and_point_cloud(studio):
    pg, _ = studio
    pg.select_option("#cut-axis", "x")
    pg.fill("#cut-pos", "0")
    pg.click("#cut")
    pg.wait_for_function("document.body.dataset.cutArea === '150000'")
    assert "0.1500 m²" in pg.inner_text("#cut-result")
    pg.fill("#cloud-count", "2000")
    pg.check("#show-points")
    pg.wait_for_function("window.scanStudio.viewer.points !== null")
    assert pg.evaluate("window.scanStudio.viewer.points.geometry.getAttribute('position').count") == 2000
    assert pg.get_attribute("#cloud-download", "href").startswith("/api/scan/points.las?n=2000")


def test_page_without_a_scan_shows_the_message(browser, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    app = create_app(scan_dir=empty, out_dir=tmp_path / "out")
    server = serve(app)
    context = browser.new_context()
    pg = context.new_page()
    pg.goto(app.config["BASE_URL"] + "/")
    pg.wait_for_function("document.getElementById('status').textContent.includes('No scan')")
    assert pg.is_hidden("#controls")
    context.close()
    server.shutdown()
