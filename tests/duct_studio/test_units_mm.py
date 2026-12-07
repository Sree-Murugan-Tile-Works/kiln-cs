"""Stage A of plan 2: every length the viewer shows is in millimetres, with the unit written out."""
import re


def test_every_dimension_label_ends_in_mm(page):
    page.wait_for_timeout(600)
    labels = page.locator(".dim-label").all_inner_texts()
    assert labels and all(re.search(r" \d+(\.\d)? mm$", text) for text in labels), labels


def test_areas_are_in_square_millimetres_with_grouped_digits(page):
    page.evaluate("window.duct.selector.selectById(['flue/outer_-y'])")
    text = page.locator("#sel-list li").inner_text()
    area = re.search(r"Area\s+([\d ]+) mm²", text)
    assert area and int(area.group(1).replace(" ", "")) == 6000 * 2000          # the 6 m x 2 m front wall
    assert "m²" not in text.replace("mm²", "")


def test_hover_tooltip_uses_square_millimetres(page):
    page.wait_for_timeout(300)
    page.evaluate("window.duct.focusPart('flue')")
    page.wait_for_timeout(300)
    p = page.evaluate("window.duct.screenPoint('side', [3000, -900, 1500])")
    page.mouse.move(p["x"], p["y"])
    page.wait_for_timeout(100)
    tip = page.locator(".tooltip").inner_text()
    assert "mm²" in tip and "m²" not in tip.replace("mm²", "")


def test_fly_through_distance_is_in_millimetres(page):
    page.get_by_role("button", name="Enter duct").click()
    page.locator("#inside-pos").fill("0.5")
    text = page.locator("#inside-info").inner_text()
    assert re.fullmatch(r"\d+ mm of \d+ mm along the flow path", text), text
    assert " m " not in text


def test_panel_headings_name_the_unit(page):
    left = page.locator("#left").inner_text().lower()          # headings are upper-cased by the page style
    assert "section cut (mm)" in left and "mm along the path" in left
    assert "key dimensions (mm)" in page.locator("#right").inner_text().lower()
