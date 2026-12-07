"""Stage 1: the 3D viewer, driven in a real browser."""
from tests.duct_studio.conftest import count_colours


def test_page_builds_every_part_with_both_materials(page):
    parts = page.evaluate("[...window.duct.world.parts.values()].map(p => [p.data.id, p.data.material])")
    assert len(parts) == 6
    assert {m for _, m in parts} == {"metal", "brick"}
    assert page.locator("#parts-list li").count() == 6
    assert page.locator("#legend li").count() == 2


def test_main_view_actually_draws_the_model(page):
    page.wait_for_timeout(500)
    assert count_colours(page, "#view-main") > 5000


def test_view_presets_move_the_camera(page):
    before = page.evaluate("window.duct.mainView.camera.position.toArray()")
    page.get_by_role("button", name="Top").click()
    top = page.evaluate("window.duct.mainView.camera.position.toArray()")
    assert top != before
    assert top[1] > abs(top[0]) and top[1] > abs(top[2])  # camera is above the model (scene Y is up)
    page.get_by_role("button", name="Front").click()
    front = page.evaluate("window.duct.mainView.camera.position.toArray()")
    assert front[2] > abs(front[0]) and front[2] > 0       # front = looking from spec -y = scene +z


def test_hiding_a_part_removes_it_from_the_view(page):
    page.wait_for_timeout(300)
    full = count_colours(page, "#view-main")
    page.locator("#parts-list li[data-part=chimney] input").uncheck()
    page.wait_for_timeout(300)
    assert not page.evaluate("window.duct.world.parts.get('chimney').root.visible")
    assert count_colours(page, "#view-main") < full * 0.7


def test_display_options_toggle(page):
    page.locator("#opt-grid").uncheck()
    page.locator("#opt-wire").check()
    page.locator("#opt-edges").uncheck()
    assert page.evaluate("window.duct.world.grid.visible") is False
    assert page.evaluate("[...window.duct.world.materials.values()].every(m => m.wireframe)")
    assert page.evaluate("[...window.duct.world.parts.values()].every(p => !p.edges.visible)")


def test_focus_part_frames_it(page):
    page.locator("#parts-list li[data-part=plate] .part-name").click()
    distance = page.evaluate(
        "window.duct.mainView.camera.position.distanceTo(window.duct.mainView.controls.target)")
    assert distance < 5  # the plate is 1.4 m across; the whole model needs ~60 m
