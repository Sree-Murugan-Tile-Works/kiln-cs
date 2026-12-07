"""Plan 3, stage E2: picking edges in the viewer, the Faces/Edges/Both filter, the edge card, the chat context."""
import pytest

# the flue is a rect tube along +x from x=0 to 6000, outside -y wall at y=-900, z from 500 to 2500
START_EDGE = "flue/edge:end_start~outer_-y"         # vertical, x=0, y=-900, z 500..2500
TOP_EDGE = "flue/edge:outer_+z~outer_-y"            # along x, y=-900, z=2500
START_MID = [0, -900, 1500]
TOP_MID = [3000, -900, 2500]
WALL_MIDDLE = [3000, -900, 1500]                    # well inside the face, far from every edge


def at(page, view, point):
    return page.evaluate(f"window.duct.screenPoint('{view}', {point})")


def click(page, view, point, dx=0, dy=0, modifiers=()):
    p = at(page, view, point)
    for m in modifiers:
        page.keyboard.down(m)
    page.mouse.click(p["x"] + dx, p["y"] + dy)
    for m in modifiers:
        page.keyboard.up(m)
    page.wait_for_timeout(60)


def selected(page):
    return page.evaluate("window.duct.selector.selected.map(s => s.id)")


@pytest.fixture(autouse=True)
def ready(page):
    page.wait_for_function("window.duct && window.duct.selector")
    page.wait_for_timeout(300)
    page.evaluate("window.duct.focusPart('flue')")
    page.wait_for_timeout(300)


def test_click_on_an_edge_selects_the_edge_in_the_side_view(page):
    click(page, "side", START_MID)
    assert selected(page) == [START_EDGE]
    kinds = page.evaluate("window.duct.selector.selected.map(s => s.kind)")
    assert kinds == ["edge"]


def test_click_a_few_pixels_off_still_picks_it_but_far_away_picks_the_face(page):
    click(page, "side", START_MID, dx=5)
    assert selected(page) == [START_EDGE]
    click(page, "side", WALL_MIDDLE)
    assert selected(page) == ["flue/outer_-y"]


def test_the_top_edge_of_the_front_wall_is_found_too(page):
    click(page, "side", TOP_MID)
    assert selected(page) == [TOP_EDGE]


def test_filter_faces_ignores_edges_and_filter_edges_ignores_faces(page):
    page.locator("#sel-filter input[value=faces]").check()
    click(page, "side", START_MID, dx=2)
    assert selected(page) == ["flue/outer_-y"]
    page.locator("#sel-filter input[value=edges]").check()
    click(page, "side", WALL_MIDDLE)
    assert selected(page) == []                                   # nothing near an edge: nothing picked
    click(page, "side", TOP_MID)
    assert selected(page) == [TOP_EDGE]


def test_edge_card_shows_length_faces_and_end_points_in_mm(page):
    click(page, "side", START_MID)
    card = page.locator(f"#sel-list li[data-edge='{START_EDGE}']")
    assert card.is_visible()
    text = card.inner_text()
    assert "2000 mm" in text and "flue/end_start" in text and "flue/outer_-y" in text
    assert "0, -900, 500" in text and "0, -900, 2500" in text


def test_shift_click_mixes_edges_and_faces_and_toggles(page):
    click(page, "side", START_MID)
    click(page, "side", WALL_MIDDLE, modifiers=["Shift"])
    assert selected(page) == [START_EDGE, "flue/outer_-y"]
    click(page, "side", START_MID, modifiers=["Shift"])
    assert selected(page) == ["flue/outer_-y"]


def test_hover_over_an_edge_shows_its_id_and_length(page):
    p = at(page, "side", START_MID)
    page.mouse.move(p["x"], p["y"])
    page.wait_for_timeout(100)
    tooltip = page.locator(".tooltip")
    assert tooltip.is_visible() and START_EDGE in tooltip.inner_text() and "2000 mm" in tooltip.inner_text()


def test_an_edge_behind_a_wall_is_not_picked_in_the_3d_view(page):
    """The far (+y) bottom edge of the flue is hidden behind the near wall when seen from the front."""
    page.evaluate("window.duct.setPreset('Front')")
    page.wait_for_timeout(300)
    page.evaluate("window.duct.focusPart('flue')")
    page.wait_for_timeout(300)
    p = at(page, "main", [3000, 900, 500])          # the far bottom edge, seen straight through the near wall
    page.mouse.click(p["x"], p["y"])
    page.wait_for_timeout(60)
    assert all("edge:" not in i or "+y" not in i for i in selected(page))


def test_selected_edge_gets_a_highlight_that_is_removed_on_clear(page):
    click(page, "side", START_MID)
    assert page.evaluate("window.duct.selector.overlays.size") == 1
    page.locator("#sel-clear").click()
    assert page.evaluate("window.duct.selector.overlays.size") == 0 and selected(page) == []


def test_edges_survive_a_model_reload_by_id(page):
    click(page, "side", START_MID)
    page.evaluate("window.duct.selector.refresh()")
    assert selected(page) == [START_EDGE]


def test_chat_context_lists_selected_edges_separately(page):
    click(page, "side", START_MID)
    click(page, "side", WALL_MIDDLE, modifiers=["Shift"])
    page.locator("#chat-input").fill("check these")
    page.locator("#chat-send").click()
    page.wait_for_timeout(400)
    text = page.locator("#chat-log").inner_text()
    assert "1 face(s)" in text and "1 edge(s)" in text
