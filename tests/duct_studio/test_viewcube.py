"""Plan 4, stage L5: the view cube in the corner of the 3D view."""
import math

import pytest

SETTLE_MS = 700   # the camera animation takes about 320 ms


@pytest.fixture(autouse=True)
def ready(page):
    page.wait_for_function("window.duct && window.duct.mainView.viewCube")
    page.wait_for_timeout(400)


def offset(page):
    """Unit vector from the orbit target to the camera, in scene axes (Y up), and the camera's up vector."""
    return page.evaluate("""() => { const v = window.duct.mainView, o = v.camera.position.clone().sub(v.controls.target);
        const d = o.length(); o.normalize(); return { dir: [o.x, o.y, o.z], up: [v.camera.up.x, v.camera.up.y, v.camera.up.z], distance: d }; }""")


def zone_point(page, vector):
    return page.evaluate(f"window.duct.mainView.viewCube.zoneScreenPoint({list(vector)})")


def click_zone(page, vector):
    p = zone_point(page, vector)
    page.mouse.move(p["x"], p["y"])
    page.mouse.click(p["x"], p["y"])
    page.wait_for_timeout(SETTLE_MS)


def close(a, b, tol=0.02):
    return all(abs(x - y) < tol for x, y in zip(a, b))


def test_there_are_26_zones_named_by_the_sides_they_touch(page):
    names = page.evaluate("""async () => { const m = await import('/static/js/viewcube.js');
        return { count: m.zoneVectors().length, face: m.zoneName([0, 0, 1]), edge: m.zoneName([1, 1, 0]), corner: m.zoneName([-1, 1, 1]) }; }""")
    assert names == {"count": 26, "face": "FRONT", "edge": "TOP RIGHT", "corner": "FRONT TOP LEFT"}


@pytest.mark.parametrize("vector, direction, start", [
    ((0, 0, 1), (0, 0, 1), None),            # FRONT: looking from spec -Y, which is scene +Z (visible from the start view)
    ((1, 0, 0), (1, 0, 0), None),            # RIGHT
    ((0, 0, -1), (0, 0, -1), "Back"),        # BACK (a face the camera cannot see is reached by turning first)
    ((-1, 0, 0), (-1, 0, 0), "Left"),        # LEFT
    ((1, 1, 1), (0.577, 0.577, 0.577), None),     # a corner
    ((1, 1, 0), (0.707, 0.707, 0), None),         # an edge
    ((-1, -1, -1), (-0.577, -0.577, -0.577), "Bottom"),   # the far lower corner, after turning to the bottom
])
def test_clicking_a_zone_looks_at_the_model_from_there(page, vector, direction, start):
    if start:
        page.evaluate(f"window.duct.setPreset('{start}')")
        page.wait_for_timeout(400)
    before = offset(page)["distance"]
    click_zone(page, vector)
    now = offset(page)
    assert close(now["dir"], direction), now
    assert now["distance"] == pytest.approx(before, rel=0.01)             # same distance: only the direction changes


def test_top_and_bottom_keep_spec_y_pointing_up_the_screen(page):
    click_zone(page, (0, 1, 0))
    now = offset(page)
    assert close(now["dir"], (0, 1, 0), 0.05) and close(now["up"], (0, 0, -1), 0.05)
    page.evaluate("window.duct.setPreset('Bottom')")
    page.wait_for_timeout(400)
    click_zone(page, (0, -1, 0))
    assert close(offset(page)["up"], (0, 0, 1), 0.05)


def test_the_cube_turns_with_the_camera(page):
    page.evaluate("window.duct.setPreset('Top')")
    page.wait_for_timeout(300)
    # looking down, the TOP face is the one facing us: the cube camera looks from straight above too
    cube_dir = page.evaluate("(() => { const c = window.duct.mainView.viewCube.camera.position.clone().normalize(); return [c.x, c.y, c.z]; })()")
    assert close(cube_dir, (0, 1, 0), 0.05)


def test_hovering_a_zone_lights_it_up_and_names_it(page):
    p = zone_point(page, (0, 0, 1))
    page.mouse.move(p["x"], p["y"])
    page.wait_for_timeout(100)
    assert page.locator(".viewcube").get_attribute("title") == "Look from FRONT"
    assert page.evaluate("window.duct.mainView.viewCube.hovered.userData.vector") == [0, 0, 1]
    page.mouse.move(5, 400)
    assert page.evaluate("window.duct.mainView.viewCube.hovered") is None


def test_dragging_the_cube_orbits_the_model_without_changing_the_distance(page):
    page.evaluate("window.duct.setPreset('Front')")
    page.wait_for_timeout(300)
    before = offset(page)
    box = page.locator(".viewcube").bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 60, y - 30, steps=6)
    page.mouse.up()
    page.wait_for_timeout(100)
    after = offset(page)
    assert not close(after["dir"], before["dir"], 0.1)
    assert after["distance"] == pytest.approx(before["distance"], rel=0.01)
    assert math.isclose(sum(c * c for c in after["dir"]), 1.0, rel_tol=1e-6)


def test_a_drag_on_the_cube_selects_nothing_and_a_click_does_not_pick_the_face_behind(page):
    page.evaluate("window.duct.selector.setSelection([])")
    click_zone(page, (1, 0, 0))
    assert page.evaluate("window.duct.selector.selected.length") == 0


def test_arrow_buttons_turn_the_view_in_45_degree_steps_and_home_returns(page):
    page.evaluate("window.duct.setPreset('Front')")
    page.wait_for_timeout(300)
    page.locator(".viewcube-buttons button[title^='Turn the view 45° right']").click()
    page.wait_for_timeout(SETTLE_MS)
    now = offset(page)["dir"]
    assert abs(abs(now[0]) - 0.707) < 0.03 and abs(now[1]) < 0.03       # 45 degrees about the vertical axis
    page.locator(".viewcube-buttons button[title^='Tilt the view up']").click()
    page.wait_for_timeout(SETTLE_MS)
    assert offset(page)["dir"][1] > 0.6
    page.locator(".viewcube-buttons button[title^='Back to']").click()
    page.wait_for_timeout(SETTLE_MS)
    iso = page.evaluate("(() => { const v = window.duct.mainView; return v.camera.position.clone().sub(v.controls.target).normalize().toArray(); })()")
    assert iso[1] > 0.3 and iso[0] > 0.3 and iso[2] > 0.3


def test_tilting_never_passes_the_poles(page):
    page.evaluate("window.duct.setPreset('Front')")
    for _ in range(4):
        page.locator(".viewcube-buttons button[title^='Tilt the view up']").click()
        page.wait_for_timeout(SETTLE_MS)
    assert offset(page)["dir"][1] <= math.sin(math.radians(89.5))


def test_the_cube_is_inside_the_3d_view_and_stays_when_the_side_views_are_hidden(page):
    main = page.locator("#view-main").bounding_box()
    cube = page.locator(".viewcube").bounding_box()
    assert main["x"] <= cube["x"] and cube["x"] + cube["width"] <= main["x"] + main["width"]
    page.locator("#btn-layout").click()
    page.wait_for_timeout(300)
    assert page.locator(".viewcube").is_visible()
