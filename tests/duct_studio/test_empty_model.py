"""The shipped model starts empty: everything must work with no parts, and the first part must show up."""
import json
import sys
from unittest import mock

import pytest
import yaml

from duct_studio.fusion_export import export_data, generate_script
from duct_studio.geometry import build_model, dimension_table
from duct_studio.mesh_export import to_obj
from duct_studio.server import DEFAULT_MODEL_DIR, SPEC_FILE
from duct_studio.spec import load_spec, parse_spec
from tests.duct_studio.conftest import SAMPLE_SPEC


def test_the_shipped_model_loads():
    spec = load_spec(DEFAULT_MODEL_DIR / SPEC_FILE)       # the owner's own data: only check that it is valid
    assert set(spec.materials) >= {"metal", "brick"}


def test_the_shipped_model_keeps_none_of_the_old_placeholder_data():
    text = (DEFAULT_MODEL_DIR / SPEC_FILE).read_text(encoding="utf-8")
    for leftover in ("chimney", "flue", "orifice", "38100", "14698", "placeholder"):
        assert leftover not in text


def test_missing_parts_key_is_still_an_error_but_empty_list_is_fine():
    assert parse_spec({"parts": []}).parts == ()
    with pytest.raises(ValueError, match="parts"):
        parse_spec({"name": "x"})


def test_empty_model_builds_with_zero_bounds_and_no_table():
    model = build_model(parse_spec({"parts": []}))
    assert model["parts"] == [] and model["bounds"] == {"min": [0, 0, 0], "max": [0, 0, 0]}
    assert dimension_table(parse_spec({"parts": []})) == []


def test_api_serves_the_empty_model(empty_app):
    data = empty_app.test_client().get("/api/model").get_json()
    assert data["parts"] == [] and data["dimension_table"] == [] and data["centerline"] == []


def test_exports_work_on_an_empty_model(empty_app):
    client = empty_app.test_client()
    spec = parse_spec({"parts": []})
    assert export_data(spec)["parts"] == []
    compile(generate_script(spec), "x", "exec")
    assert client.get("/api/export/fusion").status_code == 200
    assert to_obj(build_model(spec)).startswith("# ")
    assert client.get("/api/export/mesh.obj").status_code == 200


def test_empty_script_runs_against_the_mock_and_builds_nothing():
    adsk, core, fusion = mock.MagicMock(), mock.MagicMock(), mock.MagicMock()
    adsk.core, adsk.fusion = core, fusion
    design = mock.MagicMock()
    fusion.Design.cast.return_value = design
    script = generate_script(parse_spec({"parts": []}))
    with mock.patch.dict(sys.modules, {"adsk": adsk, "adsk.core": core, "adsk.fusion": fusion}):
        namespace = {"__name__": "x"}
        exec(compile(script, "x", "exec"), namespace)
        namespace["run"](None)
    design.rootComponent.occurrences.addNewComponent.assert_not_called()
    assert "0 parts" in core.Application.get.return_value.userInterface.messageBox.call_args.args[0]


def test_empty_page_loads_with_a_hint_and_without_errors(empty_page):
    assert empty_page.locator("#empty-hint").is_visible()
    assert empty_page.locator("#parts-list li").count() == 0
    assert empty_page.locator("#banner").is_hidden()
    assert empty_page.locator("#btn-inside").is_disabled()
    assert empty_page.locator("#dim-table tr").count() == 0


def test_every_control_is_harmless_on_an_empty_model(empty_page):
    for name in ("Iso", "Front", "Top", "Fit all", "Half section", "Clear cuts"):
        empty_page.get_by_role("button", name=name).click()
    empty_page.locator("#measure-toggle").click()
    empty_page.locator("#measure-toggle").click()
    empty_page.locator("#opt-wire").check()
    empty_page.mouse.click(700, 400)                 # clicking on nothing
    empty_page.wait_for_timeout(300)
    assert empty_page.evaluate("window.duct.selector.selected.length") == 0


def test_chat_works_on_an_empty_model(empty_page, empty_live_server):
    empty_page.locator("#chat-input").fill("The duct is round, 1250 mm across")
    empty_page.locator("#chat-send").click()
    empty_page.wait_for_function("document.querySelectorAll('#chat-log .msg.user').length === 1")
    from duct_studio.chat import read_messages
    message = read_messages(empty_live_server.config["STATE_DIR"])[0]
    assert message["text"].startswith("The duct is round") and message["context"]["selection"] == []


def test_first_part_appears_and_the_view_fits_it(empty_page, empty_live_server):
    empty_page.wait_for_selector("body[data-events=open]", state="attached")
    path = empty_live_server.config["MODEL_DIR"] / SPEC_FILE
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    raw["parts"] = [{"id": "first", "kind": "round_tube", "material": "metal", "origin": [0, 0, 0], "axis": "+x",
                     "length": 3000, "od": 800, "wall": 5}]
    path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    empty_page.wait_for_selector("#parts-list li[data-part=first]", timeout=8000)
    assert empty_page.locator("#empty-hint").is_hidden()
    empty_page.wait_for_timeout(500)
    distance = empty_page.evaluate("window.duct.mainView.camera.position.distanceTo(window.duct.mainView.controls.target)")
    assert distance < 20                              # fitted to a 3 m part, not left at the default
    from tests.duct_studio.conftest import count_colours
    assert count_colours(empty_page, "#view-main") > 2000
    assert empty_page.locator("#dim-table").inner_text().count("first") == 1


def test_going_back_to_empty_shows_the_hint_again(page, live_server):
    page.wait_for_selector("body[data-events=open]", state="attached")
    path = live_server.config["MODEL_DIR"] / SPEC_FILE
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    raw["parts"], raw["centerline"] = [], []
    path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    page.wait_for_function("window.duct.world.parts.size === 0", timeout=8000)
    assert page.locator("#empty-hint").is_visible()
    assert page.locator("#btn-inside").is_disabled()
