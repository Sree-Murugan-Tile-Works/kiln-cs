"""Stage 3: section cuts, x-ray and the fly-through camera."""
import pytest

from tests.duct_studio.conftest import count_colours


def planes(page):
    return page.evaluate("window.duct.viewport.renderer.clippingPlanes.map(p => [p.normal.toArray(), p.constant])")


def test_section_cut_creates_a_clipping_plane_per_axis(page):
    assert planes(page) == []
    page.locator(".cut[data-axis=z] .cut-on").check()
    page.locator(".cut[data-axis=z] .cut-number").fill("1000")
    page.locator(".cut[data-axis=z] .cut-number").press("Enter")
    (normal, constant), = planes(page)
    assert normal == pytest.approx([0, -1, 0])        # keeps below the cut; spec Z = scene Y
    assert constant == pytest.approx(1.0)             # 1000 mm
    page.locator(".cut[data-axis=x] .cut-on").check()
    assert len(planes(page)) == 2


def test_flip_keeps_the_other_side_and_clear_removes_cuts(page):
    page.locator(".cut[data-axis=x] .cut-on").check()
    before = planes(page)[0][0]
    page.locator(".cut[data-axis=x] .cut-flip").click()
    after = planes(page)[0][0]
    assert after == pytest.approx([-v for v in before])
    page.get_by_role("button", name="Clear cuts").click()
    assert planes(page) == []
    assert not page.locator(".cut[data-axis=x] .cut-on").is_checked()


def test_cutting_the_chimney_removes_pixels_from_the_view(page):
    page.wait_for_timeout(400)
    full = count_colours(page, "#view-side", background=(16, 21, 26))
    page.locator(".cut[data-axis=z] .cut-on").check()
    page.locator(".cut[data-axis=z] .cut-number").fill("5000")
    page.locator(".cut[data-axis=z] .cut-number").press("Enter")
    page.wait_for_timeout(400)
    assert count_colours(page, "#view-side", background=(16, 21, 26)) < full * 0.8


def test_half_section_cuts_lengthwise_at_y_zero(page):
    page.get_by_role("button", name="Half section").click()
    (normal, constant), = planes(page)
    assert constant == pytest.approx(0) and abs(normal[2]) == 1   # spec Y = scene -Z
    assert page.locator(".cut[data-axis=y] .cut-on").is_checked()


def test_cut_slider_range_comes_from_the_model_bounds(page):
    low, high = page.evaluate("(() => { const s = document.querySelector('.cut[data-axis=z] .cut-slider'); return [+s.min, +s.max]; })()")
    assert low <= -500 and high >= 38100 + 500


def test_xray_makes_a_material_see_through(page):
    page.locator("#legend li[data-material=brick] .xray").check()
    state = page.evaluate("(() => { const m = window.duct.world.materials.get('brick'); return [m.transparent, m.opacity]; })()")
    assert state[0] is True and state[1] < 0.5
    metal = page.evaluate("window.duct.world.materials.get('metal').opacity")
    assert metal == 1
    page.locator("#legend li[data-material=brick] .xray").uncheck()
    assert page.evaluate("window.duct.world.materials.get('brick').opacity") == 1


def inside_state(page):
    return page.evaluate("""(() => { const d = window.duct; return { active: d.inside.active, dist: d.inside.distance,
        pos: d.mainView.camera.position.toArray(), fov: d.mainView.camera.fov }; })()""")


def test_enter_duct_puts_the_camera_on_the_centreline(page):
    outside = inside_state(page)["pos"]
    page.get_by_role("button", name="Enter duct").click()
    state = inside_state(page)
    assert state["active"] and state["fov"] > 60
    assert state["pos"] == pytest.approx([0, 1.5, 0], abs=1e-6)       # start of the centreline, spec (0, 0, 1500)
    page.wait_for_timeout(400)
    assert count_colours(page, "#view-main") > 20000                  # the inside of the flue fills the view
    page.get_by_role("button", name="Leave duct").click()
    assert not inside_state(page)["active"]
    assert inside_state(page)["pos"] == pytest.approx(outside, abs=1e-6)


def test_slider_and_keys_move_along_the_flow_path(page):
    page.get_by_role("button", name="Enter duct").click()
    page.locator("#inside-pos").fill("0.5")
    mid = inside_state(page)
    total = page.evaluate("window.duct.inside.total")
    assert mid["dist"] == pytest.approx(total / 2, rel=1e-3)
    page.keyboard.press("w")
    assert inside_state(page)["dist"] == pytest.approx(mid["dist"] + 0.25, abs=1e-6)
    page.keyboard.press("Shift+s")
    assert inside_state(page)["dist"] == pytest.approx(mid["dist"] + 0.25 - 1.0, abs=1e-6)


def test_path_turns_up_the_chimney_and_stays_inside_the_walls(page):
    page.get_by_role("button", name="Enter duct").click()
    page.locator("#inside-pos").fill("1")
    end = inside_state(page)["pos"]
    assert end == pytest.approx([14.698, 38.0, 0], abs=1e-3)           # top of the centreline in scene metres
    # camera was inside the horizontal duct, then rode up the 1.5 m wide chimney bore
    page.locator("#inside-pos").fill("0.6")
    x, y, z = inside_state(page)["pos"]
    assert abs(x - 14.698) < 0.01 and abs(z) < 1e-6 and 1.5 < y < 38


def test_cannot_move_beyond_the_ends(page):
    page.get_by_role("button", name="Enter duct").click()
    page.keyboard.press("s")
    assert inside_state(page)["dist"] == 0
    page.evaluate("window.duct.inside.moveTo(1e9)")
    assert inside_state(page)["dist"] == pytest.approx(page.evaluate("window.duct.inside.total"))
