"""Plan 3, stage E3: the selected edge's length drawn in mm, and 'Note this length' saving it as a measurement."""
import pytest

START_EDGE = "flue/edge:end_start~outer_-y"         # vertical, length 2000 mm
START_MID = [0, -900, 1500]


@pytest.fixture(autouse=True)
def ready(page):
    page.wait_for_function("window.duct && window.duct.selector")
    page.wait_for_timeout(300)
    page.evaluate("window.duct.focusPart('flue')")
    page.wait_for_timeout(300)


def select_edge(page):
    p = page.evaluate(f"window.duct.screenPoint('side', {START_MID})")
    page.mouse.click(p["x"], p["y"])
    page.wait_for_timeout(200)


def edge_labels(page):
    return page.evaluate("[...document.querySelectorAll('.dim-label[data-dim^=\"edge:\"]')].map(e => e.textContent)")


def test_selecting_a_line_edge_shows_its_length_in_mm(page):
    select_edge(page)
    assert page.evaluate("window.duct.selector.selected.map(s => s.id)") == [START_EDGE]
    page.wait_for_function("document.querySelector('.dim-label[data-dim^=\"edge:\"]')")
    assert any("2000 mm" in t for t in edge_labels(page))


def test_clearing_the_selection_removes_the_label(page):
    select_edge(page)
    page.evaluate("window.duct.selector.setSelection([])")
    page.wait_for_timeout(200)
    assert edge_labels(page) == []


def test_note_this_length_saves_a_measurement(page):
    select_edge(page)
    page.locator(".sel-item .note-edge").click()
    page.wait_for_function("window.duct.measure.annotations[0]?.value_mm")
    note = page.evaluate("window.duct.measure.annotations[0]")
    assert abs(note["value_mm"] - 2000) < 0.5
    page.evaluate("window.duct.measure.remove(window.duct.measure.annotations[0].id)")
