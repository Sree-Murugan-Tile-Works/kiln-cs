"""Plan 4, stage L1: panels that fit the screen: foldable sections, hideable side panels, no clipped controls."""
import json

import pytest

LAYOUT_KEY = "duct-studio-layout"


@pytest.fixture
def fresh(browser, live_server):
    """Open the page as a new user would: nothing stored, so the default folding applies."""
    def open_at(width=1366, height=768, stored=None):
        context = browser.new_context(viewport={"width": width, "height": height})
        if stored is not None:
            context.add_init_script(f"if (!localStorage.getItem('{LAYOUT_KEY}')) localStorage.setItem('{LAYOUT_KEY}', {json.dumps(json.dumps(stored))});")
        pg = context.new_page()
        pg.goto(live_server.config["BASE_URL"] + "/")
        pg.wait_for_selector("body[data-ready=yes]", timeout=20000)
        opened.append(context)
        return pg
    opened = []
    yield open_at
    for context in opened:
        context.close()


def heading(page, title):
    return page.locator("h3.fold-handle", has_text=title).first


def test_new_user_sees_the_main_sections_open_and_the_rest_folded(fresh):
    page = fresh()
    for title in ("Parts", "Section cut", "Chat with Claude", "Selection"):
        assert not heading(page, title).evaluate("h => h.classList.contains('folded')"), title
    for title in ("Materials", "History", "Display", "Sketch on face"):
        assert heading(page, title).evaluate("h => h.classList.contains('folded')"), title
    assert page.locator("#opt-grid").is_hidden() and page.locator("#parts-list").is_visible()


def test_clicking_a_heading_folds_it_and_the_choice_is_remembered(fresh):
    page = fresh()
    heading(page, "Display").click()
    assert page.locator("#opt-grid").is_visible()
    heading(page, "Parts").click()
    assert page.locator("#parts-list").is_hidden()
    page.reload()
    page.wait_for_selector("body[data-ready=yes]")
    assert page.locator("#opt-grid").is_visible() and page.locator("#parts-list").is_hidden()


def test_a_heading_works_from_the_keyboard(fresh):
    page = fresh()
    h = heading(page, "History")
    h.focus()
    page.keyboard.press("Enter")
    assert page.locator("#history-list").is_visible()
    page.keyboard.press("Space")
    assert page.locator("#history-list").is_hidden()


def test_fold_all_and_open_all_buttons(fresh):
    page = fresh()
    page.locator("#btn-foldall").click()
    assert page.locator(".fold-handle:not(.folded)").count() == 0
    page.locator("#btn-foldall").click()
    assert page.locator(".fold-handle.folded").count() == 0


def test_side_panels_hide_with_buttons_and_keys_and_the_stage_grows(fresh):
    page = fresh()
    width = lambda: page.locator("#stage").bounding_box()["width"]
    before = width()
    page.locator("#btn-left").click()
    assert page.locator("#left").is_hidden() and width() > before + 150
    page.keyboard.press("]")
    assert page.locator("#right").is_hidden() and width() > 1300
    page.keyboard.press("[")
    page.keyboard.press("]")
    assert page.locator("#left").is_visible() and page.locator("#right").is_visible()
    assert abs(width() - before) < 2


def test_hidden_panel_stays_hidden_after_reload(fresh):
    page = fresh()
    page.keyboard.press("[")
    page.reload()
    page.wait_for_selector("body[data-ready=yes]")
    assert page.locator("#left").is_hidden() and page.locator("#right").is_visible()


@pytest.mark.parametrize("width, height", [(1366, 768), (1100, 700), (1920, 1080)])
def test_nothing_is_clipped_sideways_and_the_3d_view_gets_most_of_the_width(fresh, width, height):
    page = fresh(width, height, stored={"folds": {"*": "open"}})       # worst case: every section open
    for side in ("left", "right"):
        sizes = page.locator(f"#{side}").evaluate("e => [e.scrollWidth, e.clientWidth]")
        assert sizes[0] <= sizes[1], (side, sizes)
    assert page.locator("#toolbar").evaluate("e => e.scrollWidth <= e.clientWidth")
    assert page.locator("#view-main").bounding_box()["width"] > width * 0.4


def test_the_3d_view_draws_at_a_small_window_size(fresh):
    from tests.duct_studio.conftest import count_colours
    page = fresh(1100, 700)
    page.wait_for_timeout(800)
    assert count_colours(page, "#view-main") > 2000


# ---------------------------------------------------------------------------------- stage L2: resizing

def drag(page, selector, dx=0, dy=0, at=(0.5, 0.5)):
    """Drag a divider by (dx, dy), grabbing it at a fraction `at` of its box (not where two dividers cross)."""
    box = page.locator(selector).bounding_box()
    x, y = box["x"] + box["width"] * at[0], box["y"] + box["height"] * at[1]
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + dx, y + dy, steps=5)
    page.mouse.up()
    page.wait_for_timeout(100)


def width_of(page, selector):
    return page.locator(selector).bounding_box()["width"]


def test_dragging_the_left_divider_resizes_the_left_panel_within_limits(fresh):
    page = fresh(1500, 900)
    before = width_of(page, "#left")
    drag(page, "#sp-left", dx=80)
    assert width_of(page, "#left") == pytest.approx(before + 80, abs=6)
    drag(page, "#sp-left", dx=-900)
    assert width_of(page, "#left") == pytest.approx(140, abs=4)          # the lower limit
    drag(page, "#sp-left", dx=2000)
    assert width_of(page, "#left") == pytest.approx(520, abs=4)          # the upper limit


def test_dragging_the_right_divider_resizes_the_right_panel(fresh):
    page = fresh(1500, 900)
    before = width_of(page, "#right")
    drag(page, "#sp-right", dx=-90)
    assert width_of(page, "#right") == pytest.approx(before + 90, abs=6)


def test_sizes_are_remembered_and_double_click_resets_them(fresh):
    page = fresh(1500, 900)
    default = width_of(page, "#left")
    drag(page, "#sp-left", dx=60)
    page.reload()
    page.wait_for_selector("body[data-ready=yes]")
    assert width_of(page, "#left") == pytest.approx(default + 60, abs=6)
    page.locator("#sp-left").dblclick()
    assert width_of(page, "#left") == pytest.approx(default, abs=2)


def test_dividers_between_the_3d_view_and_the_top_and_side_views(fresh):
    page = fresh(1500, 900)
    before = width_of(page, "#view-top")
    drag(page, "#sp-ortho-w", dx=-120, at=(0.5, 0.2))
    assert width_of(page, "#view-top") == pytest.approx(before + 120, abs=8)
    top = page.locator("#view-top").bounding_box()["height"]
    drag(page, "#sp-ortho-h", dy=100, at=(0.7, 0.5))
    assert page.locator("#view-top").bounding_box()["height"] == pytest.approx(top + 100, abs=8)
    assert page.locator("#view-side").bounding_box()["height"] < top


def test_the_top_and_side_views_are_refitted_after_a_resize(fresh):
    page = fresh(1500, 900)
    page.wait_for_timeout(500)
    drag(page, "#sp-ortho-w", dx=250, at=(0.5, 0.2))                                    # make the ortho column much narrower
    page.wait_for_timeout(500)
    box = page.locator("#view-side").bounding_box()
    for corner in ([0, 0, 500], [14698, 0, 38100]):      # the flue start and the chimney top: both must stay in view
        p = page.evaluate(f"window.duct.screenPoint('side', {corner})")
        assert box["x"] - 2 <= p["x"] <= box["x"] + box["width"] + 2, (corner, p, box)


def test_views_below_puts_the_top_and_side_views_under_the_3d_view(fresh):
    page = fresh(1500, 900)
    page.locator("#btn-below").click()
    main, top, side = (page.locator(f"#view-{v}").bounding_box() for v in ("main", "top", "side"))
    assert top["y"] >= main["y"] + main["height"] - 2 and side["y"] >= main["y"] + main["height"] - 2
    assert side["x"] >= top["x"] + top["width"] - 2 and main["width"] > 900
    drag(page, "#sp-below", dy=-100, at=(0.5, 0.5))
    assert page.locator("#view-top").bounding_box()["height"] == pytest.approx(top["height"] + 100, abs=8)
    page.locator("#btn-below").click()                                   # back to the side-by-side layout
    assert page.locator("#view-top").bounding_box()["x"] > page.locator("#view-main").bounding_box()["x"] + 500


def test_3d_only_hides_every_view_divider_and_panel_dividers_follow_hidden_panels(fresh):
    page = fresh(1500, 900)
    page.locator("#btn-layout").click()
    assert page.locator("#sp-ortho-w").is_hidden() and page.locator("#sp-ortho-h").is_hidden()
    page.keyboard.press("[")
    assert page.locator("#sp-left").is_hidden() and page.locator("#sp-right").is_visible()
