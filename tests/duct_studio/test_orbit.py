"""Plan 4, stage L4: automatic orbit and double-click to focus."""
import pytest


@pytest.fixture(autouse=True)
def ready(page):
    page.wait_for_function("window.duct && window.duct.mainView.orbit")
    page.wait_for_timeout(300)


def azimuth(page):
    """Angle of the camera around the vertical axis, degrees, measured from the orbit target."""
    return page.evaluate("""() => { const v = window.duct.mainView, o = v.camera.position.clone().sub(v.controls.target);
        return Math.atan2(o.x, o.z) * 180 / Math.PI; }""")


def turned(page, wait=800):
    before = azimuth(page)
    page.wait_for_timeout(wait)
    return abs((azimuth(page) - before + 180) % 360 - 180)


def test_orbit_button_starts_and_stops_the_turn(page):
    assert turned(page) < 0.05                                  # still at the start
    page.locator("#btn-orbit").click()
    assert "on" in page.locator("#btn-orbit").get_attribute("class")
    running = turned(page)
    assert running > 1.0                                        # the model turns
    page.locator("#btn-orbit").click()
    assert "on" not in (page.locator("#btn-orbit").get_attribute("class") or "")
    page.wait_for_timeout(700)                                  # the damping lets the camera settle (slowly on a software GPU)
    assert turned(page) < running / 3


def test_key_o_toggles_the_orbit_but_not_while_typing(page):
    page.keyboard.press("o")
    assert page.evaluate("window.duct.mainView.orbit.on") is True
    page.keyboard.press("O")
    assert page.evaluate("window.duct.mainView.orbit.on") is False
    page.locator("#chat-input").click()
    page.keyboard.type("orbit")
    assert page.evaluate("window.duct.mainView.orbit.on") is False


def test_touching_the_view_stops_the_orbit(page):
    page.keyboard.press("o")
    box = page.locator("#view-main").bounding_box()
    page.mouse.move(box["x"] + 150, box["y"] + 300)
    page.mouse.down()
    page.mouse.move(box["x"] + 190, box["y"] + 300, steps=3)
    page.mouse.up()
    assert page.evaluate("window.duct.mainView.orbit.on") is False
    assert "on" not in (page.locator("#btn-orbit").get_attribute("class") or "")


def test_speed_slider_changes_the_turn_rate_and_is_clamped(page):
    page.locator("#orbit-speed").fill("8")                      # the slider has focus, so use the button
    page.locator("#btn-orbit").click()
    fast = turned(page)
    page.locator("#btn-orbit").click()
    page.wait_for_timeout(700)
    page.locator("#orbit-speed").fill("1")
    page.locator("#btn-orbit").click()
    slow = turned(page)
    assert fast > slow * 2
    page.evaluate("window.duct.mainView.orbit.setSpeed(100)")
    assert page.evaluate("window.duct.mainView.orbit.speed") == 8
    page.evaluate("window.duct.mainView.orbit.setSpeed(-100)")
    assert page.evaluate("window.duct.mainView.orbit.speed") == -8


def test_orbit_keeps_the_target_and_distance(page):
    before = page.evaluate("(() => { const v = window.duct.mainView; return [v.controls.target.toArray(), v.camera.position.distanceTo(v.controls.target)]; })()")
    page.keyboard.press("o")
    page.wait_for_timeout(700)
    page.keyboard.press("o")
    after = page.evaluate("(() => { const v = window.duct.mainView; return [v.controls.target.toArray(), v.camera.position.distanceTo(v.controls.target)]; })()")
    assert after[0] == pytest.approx(before[0], abs=1e-6) and after[1] == pytest.approx(before[1], rel=1e-3)


def test_double_click_moves_the_orbit_centre_to_the_point_under_the_pointer(page):
    page.evaluate("window.duct.focusPart('flue')")
    page.wait_for_timeout(300)
    target = page.evaluate("window.duct.mainView.controls.target.toArray()")
    point = page.evaluate("window.duct.screenPoint('main', [1000, -900, 1500])")     # on the flue's front wall
    page.mouse.dblclick(point["x"], point["y"])
    page.wait_for_timeout(600)
    now = page.evaluate("window.duct.mainView.controls.target.toArray()")
    assert now != pytest.approx(target, abs=1e-3)
    centre = page.evaluate("(() => { const p = window.duct.world.group.localToWorld(new window.duct.world.group.position.constructor(1000, -900, 1500)); return p.toArray(); })()")
    assert now == pytest.approx(centre, abs=0.05)               # within 5 cm (scene units are metres)


def test_double_click_on_empty_space_does_nothing(page):
    before = page.evaluate("window.duct.mainView.controls.target.toArray()")
    box = page.locator("#view-main").bounding_box()
    page.mouse.dblclick(box["x"] + 30, box["y"] + box["height"] - 30)
    page.wait_for_timeout(400)
    assert page.evaluate("window.duct.mainView.controls.target.toArray()") == pytest.approx(before, abs=1e-9)
