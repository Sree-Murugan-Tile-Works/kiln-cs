"""Plan 4, stage L3: dimension labels that do not pile up, can be grouped, and shrink in small views."""
import pytest

OVERLAP_JS = """(viewId) => {
  const labels = [...document.querySelectorAll(`#view-${viewId} .dim-label`)].filter((e) => e.style.display !== 'none');
  const boxes = labels.map((e) => ({ text: e.textContent, ...e.getBoundingClientRect().toJSON() }));
  const clashes = [];
  for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
    const p = boxes[i], q = boxes[j];
    if (p.left < q.right - 0.5 && p.right > q.left + 0.5 && p.top < q.bottom - 0.5 && p.bottom > q.top + 0.5) clashes.push([p.text, q.text]);
  }
  return { count: boxes.length, clashes };
}"""


@pytest.fixture(autouse=True)
def ready(page):
    page.wait_for_function("window.duct && window.duct.dimensions")
    page.evaluate("window.duct.fitAll()")
    page.wait_for_timeout(600)


@pytest.mark.parametrize("view", ["main", "top", "side"])
def test_no_two_visible_labels_overlap(page, view):
    page.evaluate("window.duct.focusPart('chimney')")
    page.wait_for_timeout(500)
    result = page.evaluate(OVERLAP_JS, view)
    assert result["clashes"] == [], result


def test_overlapping_labels_are_moved_apart_not_all_dropped(page):
    """Two dimension lines at the same spot: both labels should still be readable (one nudged)."""
    page.evaluate("""() => { const d = window.duct.dimensions;
        const base = d.dims.find((x) => x.id === 'flue/length');
        d.setDimensions([...d.dims.filter((x) => x.id !== 'flue/length'),
          { ...base, id: 'flue/a', label: 'A' }, { ...base, id: 'flue/b', label: 'B' }]); }""")
    page.evaluate("window.duct.focusPart('flue')")
    page.wait_for_timeout(500)
    texts = page.evaluate("[...document.querySelectorAll('#view-main .dim-label')].filter((e) => e.style.display !== 'none').map((e) => e.textContent)")
    assert any(t.startswith("A ") for t in texts) and any(t.startswith("B ") for t in texts)
    assert page.evaluate(OVERLAP_JS, "main")["clashes"] == []


def test_group_check_boxes_hide_labels_and_lines_of_that_group(page):
    page.locator("h3.fold-handle", has_text="Display").click() if page.locator("#dim-groups").is_hidden() else None
    page.evaluate("""() => { const d = window.duct.dimensions;
        d.setDimensions([...d.dims, { id: 'flue/opening_x_width', label: 'opening W', value: 500, p0: [100, -900, 800], p1: [3100, -900, 800] }]); }""")
    page.evaluate("window.duct.focusPart('flue')")
    page.wait_for_timeout(600)
    def visible(text):
        return page.evaluate("(t) => [...document.querySelectorAll('.dim-label')].some((e) => e.style.display !== 'none' && e.textContent.startsWith(t))", text)
    assert page.locator("#dim-groups input").count() == 3
    assert visible("opening W")
    page.locator("#dim-groups input[data-group=openings]").uncheck()
    page.wait_for_timeout(300)
    assert not visible("opening W") and visible("L ")
    last = page.evaluate("window.duct.dimensions.lines.children.at(-1).visible")
    assert last is False
    page.locator("#dim-groups input[data-group=openings]").check()
    page.locator("#dim-groups input[data-group=sizes]").uncheck()
    page.wait_for_timeout(300)
    assert visible("opening W") and not visible("L ")


def test_group_of_classifies_by_id_and_kind(page):
    result = page.evaluate("""async () => { const m = await import('/static/js/dims.js');
        return [m.groupOf({ id: 'a/length', label: 'L' }), m.groupOf({ id: 'a/o1_width', label: 'opening W' }),
                m.groupOf({ id: 'n1', label: 'x', kind: 'note' })]; }""")
    assert result == ["sizes", "openings", "notes"]


def test_small_views_get_smaller_labels(page):
    page.locator("#btn-below").click()
    page.wait_for_timeout(500)
    classes = page.evaluate("[...document.querySelectorAll('.labels')].map((e) => [e.parentElement.id, e.classList.contains('small')])")
    small = dict(classes)
    assert small["view-main"] is False
    page.keyboard.press("[")
    page.keyboard.press("]")
    page.set_viewport_size({"width": 700, "height": 600})
    page.wait_for_timeout(500)
    small = dict(page.evaluate("[...document.querySelectorAll('.labels')].map((e) => [e.parentElement.id, e.classList.contains('small')])"))
    assert small["view-top"] is True
