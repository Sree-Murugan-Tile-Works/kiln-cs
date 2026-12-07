"""Stage 4: picking faces in every view."""
import pytest

CHIMNEY_FRONT = [14698, -832, 20000]   # on the -y wall of the chimney at 20 m (wall is tapered)
FLUE_FRONT = [3000, -900, 1500]        # on the -y wall of the flue


@pytest.fixture(autouse=True)
def faces_only(page):
    """These tests are about faces; at this zoom an edge is often within a few pixels (see test_edge_picking)."""
    page.wait_for_function("window.duct && window.duct.selector")
    page.evaluate("window.duct.selector.filter = 'faces'")


def at(page, view, point):
    return page.evaluate(f"window.duct.screenPoint('{view}', {point})")


def click(page, view, point, modifiers=(), button="left"):
    p = at(page, view, point)
    for m in modifiers:
        page.keyboard.down(m)
    page.mouse.click(p["x"], p["y"], button=button)
    for m in modifiers:
        page.keyboard.up(m)
    page.wait_for_timeout(50)


def selected(page):
    return page.evaluate("window.duct.selector.selected.map(s => s.id)")


@pytest.mark.parametrize("view", ["main", "side"])
def test_click_selects_the_face_under_the_pointer(page, view):
    page.wait_for_timeout(300)
    click(page, view, CHIMNEY_FRONT)
    assert selected(page) == ["chimney/outer_-y"]
    card = page.locator("#sel-list li[data-face='chimney/outer_-y']")
    assert card.is_visible()
    text = card.inner_text()
    assert "Brick chimney" in text and "mm²" in text and "Brick" in text
    assert page.locator("#sel-empty").is_hidden()


def test_top_view_picks_the_rim_of_the_chimney(page):
    page.wait_for_timeout(300)
    click(page, "top", [14698 + 570, 0, 38100])   # between the 457 mm inner and 687 mm outer half-width at the top
    assert selected(page) == ["chimney/end_end"]
    click(page, "top", [14698, 0, 38100])         # straight down the open bore: nothing to hit
    assert selected(page) == []


def test_shift_click_adds_and_toggles(page):
    page.wait_for_timeout(300)
    click(page, "side", CHIMNEY_FRONT)
    click(page, "side", FLUE_FRONT, modifiers=["Shift"])
    assert selected(page) == ["chimney/outer_-y", "flue/outer_-y"]
    assert page.locator("#sel-list li").count() == 2
    click(page, "side", FLUE_FRONT, modifiers=["Shift"])
    assert selected(page) == ["chimney/outer_-y"]
    click(page, "side", FLUE_FRONT)      # plain click replaces the selection
    assert selected(page) == ["flue/outer_-y"]


def test_click_on_empty_space_clears(page):
    page.wait_for_timeout(300)
    click(page, "side", CHIMNEY_FRONT)
    click(page, "side", [0, 0, 30000])   # sky, nothing there
    assert selected(page) == []
    assert page.locator("#sel-empty").is_visible()


def test_dragging_the_camera_does_not_select(page):
    page.wait_for_timeout(300)
    p = at(page, "main", CHIMNEY_FRONT)
    page.mouse.move(p["x"], p["y"])
    page.mouse.down()
    page.mouse.move(p["x"] + 60, p["y"] + 20, steps=5)
    page.mouse.up()
    assert selected(page) == []


def test_hover_shows_a_tooltip_with_the_face_id(page):
    page.wait_for_timeout(300)
    p = at(page, "side", FLUE_FRONT)
    page.mouse.move(p["x"], p["y"])
    page.wait_for_timeout(100)
    tip = page.locator(".tooltip")
    assert tip.is_visible() and tip.inner_text().startswith("flue/outer_-y")
    page.mouse.move(5, 500)   # over the left panel
    page.wait_for_timeout(100)
    assert tip.is_hidden()


def test_alt_click_picks_the_face_behind(page):
    page.wait_for_timeout(300)
    click(page, "side", CHIMNEY_FRONT, modifiers=["Alt"])
    assert selected(page) == ["chimney/inner_-y"]


def test_picking_ignores_geometry_removed_by_a_section_cut(page):
    page.wait_for_timeout(300)
    page.get_by_role("button", name="Half section").click()    # removes everything with y < 0
    click(page, "side", CHIMNEY_FRONT)
    assert selected(page) == ["chimney/inner_+y"]


def test_hidden_parts_cannot_be_picked(page):
    page.wait_for_timeout(300)
    page.locator("#parts-list li[data-part=chimney] input").uncheck()
    click(page, "side", CHIMNEY_FRONT)
    assert selected(page) == []


def test_selected_face_gets_a_highlight_made_of_its_own_triangles(page):
    page.wait_for_timeout(300)
    click(page, "side", CHIMNEY_FRONT)
    info = page.evaluate("""(() => { const o = [...window.duct.selector.overlays.values()][0];
        return { tris: o.geometry.index.count / 3, parent: o.parent !== null }; })()""")
    assert info["parent"] and info["tris"] == 2        # a flat side face is two triangles


def test_select_by_id_and_clear_button(page):
    page.evaluate("window.duct.selector.selectById(['plate/end_start', 'nope/x', 'duct_1/outer'])")
    assert selected(page) == ["plate/end_start", "duct_1/outer"]
    assert "curved" in page.locator("#sel-list li[data-face='duct_1/outer']").inner_text()
    page.locator("#sel-clear").click()
    assert selected(page) == []
