"""Stage 7: the page follows edits made to the spec on disk, and history can undo them."""
import yaml

from duct_studio.server import SPEC_FILE
from duct_studio.sketches import SKETCHES_FILE


def spec_path(app):
    return app.config["MODEL_DIR"] / SPEC_FILE


def edit(app, mutate):
    raw = yaml.safe_load(spec_path(app).read_text(encoding="utf-8"))
    mutate(raw)
    spec_path(app).write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")


def part(raw, pid):
    return next(p for p in raw["parts"] if p["id"] == pid)


def chimney_length(page):
    return page.evaluate("window.duct.world.parts.get('chimney').data.length")


def test_event_stream_connects(page):
    page.wait_for_selector("body[data-events=open]", state="attached", timeout=5000)


def test_editing_the_spec_updates_the_open_page(page, live_server):
    page.wait_for_selector("body[data-events=open]", state="attached")
    edit(live_server, lambda r: part(r, "chimney").update(length=40000))
    page.wait_for_function("window.duct.world.parts.get('chimney').data.length === 40000", timeout=8000)
    toast = page.locator("#toast")
    toast.wait_for(state="visible")
    assert "Model updated" in toast.inner_text() and "chimney: length 38100 -> 40000" in toast.inner_text()
    assert page.evaluate("window.duct.world.box().max.y") > 39.9      # the mesh really grew (metres)


def test_view_selection_cuts_and_visibility_survive_a_reload(page, live_server):
    page.wait_for_selector("body[data-events=open]", state="attached")
    page.evaluate("window.duct.selector.selectById(['flue/outer_-y'])")
    page.locator(".cut[data-axis=z] .cut-on").check()
    page.locator(".cut[data-axis=z] .cut-number").fill("3000")
    page.locator(".cut[data-axis=z] .cut-number").press("Enter")
    page.locator("#parts-list li[data-part=fan] input").uncheck()
    page.locator("#legend li[data-material=metal] .xray").check()
    page.locator("#opt-wire").check()
    page.evaluate("window.duct.mainView.camera.position.set(12, 8, 20); window.duct.mainView.controls.update()")
    camera = page.evaluate("window.duct.mainView.camera.position.toArray()")
    edit(live_server, lambda r: part(r, "flue").update(length=7000))
    page.wait_for_function("window.duct.world.parts.get('flue').data.length === 7000", timeout=8000)
    assert page.evaluate("window.duct.mainView.camera.position.toArray()") == camera
    assert page.evaluate("window.duct.selector.selected.map(s => s.id)") == ["flue/outer_-y"]
    assert page.evaluate("window.duct.section.cuts[2].position") == 3000
    assert page.evaluate("window.duct.world.parts.get('fan').root.visible") is False
    assert not page.locator("#parts-list li[data-part=fan] input").is_checked()
    assert page.evaluate("window.duct.world.materials.get('metal').opacity") < 0.5
    assert page.evaluate("[...window.duct.world.materials.values()].every(m => m.wireframe)")


def test_display_options_are_not_bound_twice(page, live_server):
    page.wait_for_selector("body[data-events=open]", state="attached")
    for length in (6500, 6600):
        edit(live_server, lambda r, n=length: part(r, "flue").update(length=n))
        page.wait_for_function(f"window.duct.world.parts.get('flue').data.length === {length}", timeout=8000)
    page.locator("#opt-grid").uncheck()
    assert page.evaluate("window.duct.world.grid.visible") is False


def test_a_broken_spec_shows_a_banner_and_fixing_it_clears_it(page, live_server):
    page.wait_for_selector("body[data-events=open]", state="attached")
    good = spec_path(live_server).read_text(encoding="utf-8")
    spec_path(live_server).write_text(good.replace("length: 6000", "length: -5"), encoding="utf-8")
    page.wait_for_function("!document.getElementById('banner').hidden", timeout=8000)
    assert "Spec error" in page.locator("#banner").inner_text() and "length" in page.locator("#banner").inner_text()
    assert chimney_length(page) == 38100                      # the last good model stays on screen
    assert any("422" in e for e in page.duct_errors)          # the browser logs the failed fetch; expected here
    page.duct_errors.clear()
    spec_path(live_server).write_text(good, encoding="utf-8")
    page.wait_for_function("document.getElementById('banner').hidden", timeout=8000)


def test_history_lists_changes_and_restore_undoes_one(page, live_server):
    page.wait_for_selector("body[data-events=open]", state="attached")
    edit(live_server, lambda r: part(r, "chimney").update(length=41000))
    page.wait_for_function("window.duct.world.parts.get('chimney').data.length === 41000", timeout=8000)
    page.wait_for_function("document.querySelectorAll('#history-list li').length >= 2")
    entries = page.locator("#history-list li")
    assert "chimney: length 38100 -> 41000" in entries.first.inner_text()
    entries.last.locator(".restore").click()
    page.wait_for_function("window.duct.world.parts.get('chimney').data.length === 38100", timeout=8000)
    assert yaml.safe_load(spec_path(live_server).read_text(encoding="utf-8"))["parts"][-1]["length"] == 38100
    page.wait_for_function("document.querySelectorAll('#history-list li').length >= 3")   # the edited version was kept


def test_sketches_written_to_disk_appear_in_the_page(page, live_server):
    page.wait_for_selector("body[data-events=open]", state="attached")
    path = live_server.config["MODEL_DIR"] / SKETCHES_FILE
    path.write_text(yaml.safe_dump({"sketches": [{"id": "x1", "name": "From Claude", "face": "flue/outer_-y",
                    "shapes": [{"type": "circle", "a": 0, "b": 0, "r": 100}]}]}), encoding="utf-8")
    page.wait_for_selector("#sketch-list li[data-sketch=x1]", timeout=8000)
    assert "From Claude" in page.locator("#sketch-list li[data-sketch=x1]").inner_text()
