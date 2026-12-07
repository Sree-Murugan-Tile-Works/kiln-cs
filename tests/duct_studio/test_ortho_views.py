"""Stage 2: top and side orthographic views and dimension labels."""
from tests.duct_studio.conftest import count_colours


def cam(page, view_id):
    return page.evaluate(f"""(() => {{
        const v = window.duct.viewport.view('{view_id}');
        return {{ ortho: v.camera.isOrthographicCamera, pos: v.camera.position.toArray(),
                  target: v.controls.target.toArray(), zoom: v.camera.zoom, half: v.halfHeight }};
    }})()""")


def test_all_three_views_draw_something(page):
    page.wait_for_timeout(500)
    for view in ("#view-main", "#view-top", "#view-side"):
        assert count_colours(page, view, background=(16, 21, 26)) > 1500, view


def test_ortho_cameras_look_along_the_right_axes(page):
    top, side = cam(page, "top"), cam(page, "side")
    assert top["ortho"] and side["ortho"]
    assert top["pos"][1] > top["target"][1]            # top: camera above (scene Y is up)
    assert side["pos"][2] > side["target"][2]          # side: camera on spec -y = scene +z


def test_ortho_views_show_the_whole_model_after_fit(page):
    # the side view must fit the 38.1 m chimney: half height at least 19 m
    assert cam(page, "side")["half"] >= 19.0
    # the top view fits the 15.7 m length
    top = page.evaluate("(() => { const v = window.duct.viewport.view('top'); const r = window.duct.viewport.rect(v); return v.halfHeight * r.w / r.h; })()")
    assert top >= 7.8


def test_wheel_zoom_and_fit_button(page):
    box = page.locator("#view-side").bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.wheel(0, -600)
    page.wait_for_timeout(400)
    assert cam(page, "side")["zoom"] > 1.2
    page.locator("#view-side .view-fit").click()
    page.wait_for_timeout(400)
    zooms = [cam(page, "side")["zoom"]]
    page.wait_for_timeout(400)
    zooms.append(cam(page, "side")["zoom"])
    assert zooms == [1, 1], zooms


def test_dimension_labels_show_values_from_the_spec(page):
    page.wait_for_timeout(500)
    label = page.locator("#view-side .dim-label[data-dim='chimney/length']")
    assert label.is_visible() and label.inner_text() == "L 38100 mm"
    assert page.locator("#view-top .dim-label[data-dim='flue/width']").inner_text() == "W (in) 1340 mm"   # 1800 outside - 2 x 230


def test_dimension_labels_can_be_switched_off(page):
    page.wait_for_timeout(500)
    page.locator("#opt-dims").uncheck()
    page.wait_for_timeout(300)
    assert page.locator(".dim-label").count() == 0
    page.locator("#opt-dims").check()
    page.wait_for_timeout(500)
    assert page.locator("#view-side .dim-label:visible").count() > 0


def test_3d_only_layout_hides_ortho_views(page):
    page.locator("#btn-layout").click()
    assert not page.locator("#view-top").is_visible() and not page.locator("#view-side").is_visible()
    assert page.locator("#view-main").is_visible()
    page.locator("#btn-layout").click()
    assert page.locator("#view-top").is_visible()


def test_focus_part_reframes_the_ortho_views(page):
    page.locator("#parts-list li[data-part=plate] .part-name").click()
    assert cam(page, "side")["half"] < 2.0
    assert abs(cam(page, "side")["target"][0] - 9.703) < 0.05   # plate centre x = 9.703 m
