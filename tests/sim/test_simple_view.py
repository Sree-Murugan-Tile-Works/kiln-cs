"""The simple view is built in the browser, so these checks guard what Python can see: that every setting
and every dial value it asks for exists, so a renamed parameter or record key cannot break it quietly."""
import re
from pathlib import Path

import pytest

from sim.loop import ClosedLoop
from sim.params import PARAM_SPECS
from sim.server import create_app, STATIC_DIR

APP_JS = (Path(STATIC_DIR) / "app.js").read_text(encoding="utf-8")


@pytest.fixture()
def client():
    app = create_app(autostart=False)
    yield app.test_client()
    app.config["RUNNER"].stop()
    app.config["KILN_RUNNER"].stop()


def _simple_param_names() -> list[str]:
    block = re.search(r"const SIMPLE_PARAMS = \[(.*?)\];", APP_JS, re.S).group(1)
    return re.findall(r'"(\w+)"', block)


def test_simple_settings_are_real_parameters():
    names = _simple_param_names()
    known = {spec.name for spec in PARAM_SPECS}
    assert names, "no simple settings found"
    assert set(names) <= known, set(names) - known
    assert {"kp", "ki", "kd", "t_amb_c"} <= set(names)          # the settings the owner asked for


def test_dials_only_use_existing_parameters_and_record_keys():
    known = {spec.name for spec in PARAM_SPECS}
    record = ClosedLoop().step()
    gauges = APP_JS.split("const GAUGES = [", 1)[1].split("\n];", 1)[0]
    for name in set(re.findall(r"\bv\.(\w+)", gauges)):
        assert name in known, f"dial uses unknown parameter {name}"
    for key in set(re.findall(r"\br\.(\w+)", gauges)):
        assert key in record, f"dial uses unknown record key {key}"


def test_page_has_view_toggle_and_dial_host(client):
    page = client.get("/").data
    assert b'id="view-seg"' in page and b'id="gauges"' in page and b'id="simple-groups"' in page
    assert client.get("/static/gauges.js").status_code == 200


def test_simple_view_charts_exist_and_are_a_subset_of_all_charts():
    ids = re.findall(r'"(\w+)"', re.search(r"const SIMPLE_CHART_IDS = \[(.*?)\];", APP_JS, re.S).group(1))
    all_ids = re.findall(r'\{ id: "(\w+)", title:', APP_JS)
    assert ids == ["flow", "rpm"]
    assert set(ids) <= set(all_ids) and len(all_ids) > len(ids)
