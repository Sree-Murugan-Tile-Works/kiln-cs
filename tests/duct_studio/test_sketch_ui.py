"""Stage 5: sketching on a face, with real mouse clicks."""
import pytest

FACE = "flue/outer_-y"   # flat 6000 x 2000 mm wall facing the front


def setup_sketch(page, face=FACE, step=100):
    """Focus the flue, select a face and start a sketch with a coarse snap so pixel error does not matter."""
    page.wait_for_timeout(300)
    page.evaluate("window.duct.focusPart('flue')")
    page.wait_for_timeout(300)
    page.evaluate(f"window.duct.selector.selectById(['{face}'])")
    page.get_by_role("button", name="New sketch on selected face").click()
    page.locator("#sketch-step").fill(str(step))
    page.locator("#sketch-step").press("Enter")


def face_point(page, a, b, face=FACE):
    """Page coordinates in the side view of the face-local point (a, b)."""
    return page.evaluate(f"""(() => {{ const s = window.duct.sketch; const p = s._toWorld(s.frame('{face}'), [{a}, {b}], 0);
        return window.duct.screenPoint('side', p.toArray()); }})()""")


def click_at(page, a, b, **kw):
    p = face_point(page, a, b)
    page.mouse.click(p["x"], p["y"], **kw)
    page.wait_for_timeout(40)


def shapes(page):
    return page.evaluate("window.duct.sketch.active.shapes")


def test_start_button_needs_exactly_one_flat_face(page):
    button = page.get_by_role("button", name="New sketch on selected face")
    assert button.is_disabled()
    page.evaluate("window.duct.selector.selectById(['duct_1/outer'])")      # curved
    assert button.is_disabled()
    page.evaluate("window.duct.selector.selectById(['flue/outer_-y', 'flue/outer_+y'])")
    assert button.is_disabled()
    page.evaluate("window.duct.selector.selectById(['flue/outer_-y'])")
    assert button.is_enabled()


def test_draw_a_rectangle(page):
    setup_sketch(page)
    assert page.locator("#sketch-editor").is_visible()
    page.locator(".tool[data-tool=rect]").click()
    click_at(page, -1000, -300)
    click_at(page, 1000, 300)
    assert shapes(page) == [{"type": "rect", "a": -1000, "b": -300, "w": 2000, "h": 600}]
    row = page.locator("#shape-list li").first
    assert row.locator("input[data-field=w]").input_value() == "2000"


def test_circle_line_and_polyline(page):
    setup_sketch(page)
    page.locator(".tool[data-tool=circle]").click()
    click_at(page, 0, 0)
    click_at(page, 300, 0)
    page.locator(".tool[data-tool=line]").click()
    click_at(page, -1000, 0)
    click_at(page, -500, 400)
    page.locator(".tool[data-tool=polyline]").click()
    click_at(page, 500, -400)
    click_at(page, 1000, -400)
    p = face_point(page, 1000, 400)
    page.mouse.dblclick(p["x"], p["y"])
    result = shapes(page)
    assert result[0] == {"type": "circle", "a": 0, "b": 0, "r": 300}
    assert result[1] == {"type": "line", "a1": -1000, "b1": 0, "a2": -500, "b2": 400}
    assert result[2] == {"type": "polyline", "points": [[500, -400], [1000, -400], [1000, 400]]}


def test_zero_size_shapes_are_ignored(page):
    setup_sketch(page)
    page.locator(".tool[data-tool=rect]").click()
    click_at(page, 100, 100)
    click_at(page, 100, 500)       # zero width
    assert shapes(page) == []
    page.locator(".tool[data-tool=circle]").click()
    click_at(page, 100, 100)
    click_at(page, 100, 100)       # zero radius
    assert shapes(page) == []


def test_typed_numbers_edit_the_shape_and_bad_input_is_refused(page):
    setup_sketch(page)
    page.locator(".tool[data-tool=rect]").click()
    click_at(page, -500, -200)
    click_at(page, 500, 200)
    width = page.locator("#shape-list input[data-field=w]")
    width.fill("1234.5")
    width.press("Enter")
    assert shapes(page)[0]["w"] == 1234.5
    width.fill("-4")
    width.press("Enter")
    assert shapes(page)[0]["w"] == 1234.5
    assert width.input_value() == "1234.5"


def test_escape_cancels_pending_shape_then_leaves_and_delete_removes_last(page):
    setup_sketch(page)
    page.locator(".tool[data-tool=rect]").click()
    click_at(page, 0, 0)
    assert page.evaluate("window.duct.sketch.points.length") == 1
    page.keyboard.press("Escape")
    assert page.evaluate("window.duct.sketch.points.length") == 0 and page.evaluate("window.duct.sketch.mode")
    click_at(page, 0, 0)
    click_at(page, 200, 200)
    click_at(page, 300, 300)
    click_at(page, 500, 500)
    assert len(shapes(page)) == 2
    page.keyboard.press("Delete")
    assert len(shapes(page)) == 1
    page.keyboard.press("Escape")
    assert not page.evaluate("window.duct.sketch.mode")
    assert page.evaluate("window.duct.selector.enabled")


def test_clicks_draw_instead_of_selecting_and_dragging_does_not_draw(page):
    setup_sketch(page)
    page.locator(".tool[data-tool=rect]").click()
    before = page.evaluate("window.duct.selector.selected.map(s => s.id)")
    click_at(page, 200, 200)
    assert page.evaluate("window.duct.selector.selected.map(s => s.id)") == before
    p = face_point(page, 800, 800)
    page.mouse.move(p["x"], p["y"])
    page.mouse.down()
    page.mouse.move(p["x"] + 50, p["y"] + 30, steps=4)
    page.mouse.up()
    assert page.evaluate("window.duct.sketch.points.length") == 1      # still only the first click


def test_snap_step_and_snap_off(page):
    setup_sketch(page, step=250)
    page.locator(".tool[data-tool=line]").click()
    click_at(page, 260, 10)
    click_at(page, 760, 510)
    line = shapes(page)[0]
    assert all(line[k] % 250 == 0 for k in ("a1", "b1", "a2", "b2"))
    page.locator("#sketch-snap").uncheck()
    page.locator(".tool[data-tool=line]").click()
    click_at(page, 137, 211)
    click_at(page, 411, 333)
    assert shapes(page)[1]["a1"] % 250 != 0


def test_sketch_is_saved_reloaded_and_listed(page, live_server):
    setup_sketch(page)
    page.locator("#sketch-name").fill("Inspection door")
    page.locator("#sketch-name").press("Enter")
    page.locator("#sketch-note").fill("door for soot cleaning")
    page.locator("#sketch-note").press("Enter")
    page.locator(".tool[data-tool=rect]").click()
    click_at(page, -500, -500)
    click_at(page, 500, 500)
    page.keyboard.press("Escape")
    page.wait_for_timeout(700)    # debounced save
    saved = page.request.get(live_server.config["BASE_URL"] + "/api/sketches").json()["sketches"]
    assert saved[0]["name"] == "Inspection door" and saved[0]["note"] == "door for soot cleaning"
    assert saved[0]["face"] == FACE and saved[0]["shapes"][0]["w"] == 1000
    page.reload()
    page.wait_for_selector("body[data-ready=yes]")
    row = page.locator("#sketch-list li").first
    assert "Inspection door" in row.inner_text() and FACE in row.inner_text()
    assert page.evaluate("window.duct.sketch.group.children.length") > 1      # drawn again after reload


def test_sketch_lines_are_in_the_scene_and_can_be_hidden(page):
    setup_sketch(page)
    page.locator(".tool[data-tool=rect]").click()
    click_at(page, -500, -500)
    click_at(page, 500, 500)
    page.keyboard.press("Escape")
    lines = lambda: page.evaluate("window.duct.sketch.group.children.filter(c => c.isLine).length")
    assert lines() == 1
    page.locator("#sketch-show").uncheck()
    assert lines() == 0


def test_delete_sketch_and_stale_face_warning(page, live_server):
    page.request.put(live_server.config["BASE_URL"] + "/api/sketches", data={"sketches": [
        {"id": "old", "name": "Old", "face": "ghost/outer", "shapes": []}]})
    page.reload()
    page.wait_for_selector("body[data-ready=yes]")
    assert "face missing" in page.locator("#sketch-list li[data-sketch=old]").inner_text()
    page.locator("#sketch-list li[data-sketch=old] .del").click()
    assert page.locator("#sketch-list li").count() == 0


def test_pure_helpers(page):
    result = page.evaluate("""(async () => {
        const m = await import('/static/js/sketch.js');
        return { rect: m.shapeToPolylines({type: 'rect', a: 1, b: 2, w: 3, h: 4})[0],
                 circle: m.shapeToPolylines({type: 'circle', a: 0, b: 0, r: 5})[0].length,
                 none: m.buildShape('rect', [[0, 0]]), poly1: m.buildShape('polyline', [[0, 0]]),
                 rectFlip: m.buildShape('rect', [[5, 5], [1, 2]]) };
    })()""")
    assert result["rect"] == [[1, 2], [4, 2], [4, 6], [1, 6], [1, 2]]
    assert result["circle"] == 65 and result["none"] is None and result["poly1"] is None
    assert result["rectFlip"] == {"type": "rect", "a": 1, "b": 2, "w": 4, "h": 3}
