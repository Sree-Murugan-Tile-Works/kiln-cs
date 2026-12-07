"""Stage 8: measure tool, saved annotations and the key-dimension table."""
import math

import pytest
import yaml

from duct_studio.annotations import ANNOTATIONS_FILE

# corners of the flue's front wall (face flue/outer_-y), spec mm
LOW_LEFT = [0, -900, 500]
UP_RIGHT = [6000, -900, 2500]


def corner_click(page, corner, inward):
    """Click a few pixels inside a corner of the wall, so the click must snap to the exact corner."""
    p = page.evaluate(f"window.duct.screenPoint('side', {corner})")
    page.mouse.click(p["x"] + 6 * inward[0], p["y"] - 6 * inward[1])
    page.wait_for_timeout(50)


def start(page):
    page.wait_for_timeout(300)
    page.evaluate("window.duct.focusPart('flue')")
    page.wait_for_timeout(300)
    page.locator("#measure-toggle").click()


def measure_corners(page):
    corner_click(page, LOW_LEFT, (1, 1))
    corner_click(page, UP_RIGHT, (-1, -1))


def test_two_clicks_measure_between_snapped_corners(page):
    start(page)
    measure_corners(page)
    assert page.evaluate("window.duct.measure.points") == [[0, -900, 500], [6000, -900, 2500]]
    text = page.locator("#measure-result").inner_text()
    assert f"{math.hypot(6000, 2000):.1f} mm" in text and "dx 6000.0" in text and "dz 2000.0" in text
    assert page.locator("#measure-save").is_enabled()


def test_measuring_switches_selection_off_and_a_third_click_starts_over(page):
    start(page)
    assert page.evaluate("window.duct.selector.enabled") is False
    measure_corners(page)
    corner_click(page, LOW_LEFT, (1, 1))
    assert len(page.evaluate("window.duct.measure.points")) == 1
    assert page.evaluate("window.duct.selector.selected.length") == 0
    page.locator("#measure-toggle").click()
    assert page.evaluate("window.duct.selector.enabled") is True
    assert page.evaluate("window.duct.measure.points") == []


def test_dragging_does_not_pick_a_point(page):
    start(page)
    p = page.evaluate(f"window.duct.screenPoint('side', {LOW_LEFT})")
    page.mouse.move(p["x"] + 6, p["y"] - 6)
    page.mouse.down()
    page.mouse.move(p["x"] + 60, p["y"] - 30, steps=4)
    page.mouse.up()
    assert page.evaluate("window.duct.measure.points") == []


def test_save_draws_a_label_lists_it_and_stores_it(page, live_server):
    start(page)
    measure_corners(page)
    page.locator("#measure-label").fill("Flue diagonal")
    page.locator("#measure-save").click()
    page.wait_for_selector("#note-list li[data-note=m1]")
    assert "Flue diagonal" in page.locator("#note-list li").inner_text()
    page.wait_for_timeout(400)
    label = page.locator("#view-side .dim-label.note[data-dim='note:m1']")
    assert label.is_visible() and label.inner_text() == "Flue diagonal 6324.6 mm"
    saved = yaml.safe_load((live_server.config["MODEL_DIR"] / ANNOTATIONS_FILE).read_text(encoding="utf-8"))
    assert saved["annotations"][0]["value_mm"] == 6324.56 and saved["annotations"][0]["p1"] == [6000, -900, 2500]
    assert "Flue diagonal" in page.locator("#dim-table").inner_text()
    assert page.evaluate("window.duct.measure.points") == []


def test_annotations_survive_a_reload_and_can_be_deleted(page, live_server):
    start(page)
    measure_corners(page)
    page.locator("#measure-save").click()
    page.wait_for_selector("#note-list li[data-note=m1]")
    page.reload()
    page.wait_for_selector("#note-list li[data-note=m1]")
    assert "M1" in page.locator("#note-list li").inner_text()
    page.locator("#note-list li[data-note=m1] .del").click()
    page.wait_for_function("document.querySelectorAll('#note-list li').length === 0")
    saved = yaml.safe_load((live_server.config["MODEL_DIR"] / ANNOTATIONS_FILE).read_text(encoding="utf-8"))
    assert saved["annotations"] == []


def test_annotations_written_to_disk_appear(page, live_server):
    page.wait_for_selector("body[data-events=open]", state="attached")
    (live_server.config["MODEL_DIR"] / ANNOTATIONS_FILE).write_text(yaml.safe_dump({"annotations": [
        {"id": "c1", "label": "From Claude", "p0": [0, 0, 0], "p1": [0, 0, 1000]}]}), encoding="utf-8")
    page.wait_for_selector("#note-list li[data-note=c1]", timeout=8000)


def test_key_dimension_table_lists_every_part(page):
    text = page.locator("#dim-table").inner_text()
    for part in ("flue", "fan", "duct_1", "plate", "duct_2", "chimney"):
        assert part in text
    rows = page.locator("#dim-table tr:not(.group)")
    assert rows.count() > 15
    chimney_length = page.locator("#dim-table tr", has_text="L").filter(has_text="38100")
    assert chimney_length.count() >= 1


def test_measure_is_refused_while_sketching(page):
    page.wait_for_timeout(300)
    page.evaluate("window.duct.selector.selectById(['flue/outer_-y'])")
    page.get_by_role("button", name="New sketch on selected face").click()
    page.locator("#measure-toggle").click()
    assert page.evaluate("window.duct.measure.active") is False
    assert "Finish the sketch first" in page.locator("#toast").inner_text()
    page.locator("#sketch-done").click()
    page.locator("#measure-toggle").click()
    assert page.evaluate("window.duct.measure.active") is True
    page.get_by_role("button", name="New sketch on selected face").click()      # ignored while measuring
    assert page.evaluate("window.duct.sketch.mode") is False
