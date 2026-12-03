"""``sim.web_api`` is the one place the /api routes live. Flask (dev machine) and the browser build (Pyodide)
both call it, so these tests check that the two entry points agree and that errors are handled the same way."""
import json

import pytest

from sim.server import create_app


@pytest.fixture()
def pair():
    app = create_app(autostart=False)
    yield app.test_client(), app.config["API"], app.config["RUNNER"]
    app.config["RUNNER"].stop()
    app.config["KILN_RUNNER"].stop()


def test_read_routes_agree_between_flask_and_the_json_entry_point(pair):
    client, api, runner = pair
    runner.advance(3)
    for path in ("/api/specs", "/api/state", "/api/state?since=1", "/api/kiln/state"):
        flask_body = client.get(path).get_json()
        status, text = api.handle_json("GET", path)
        assert status == 200, path
        assert json.loads(text) == flask_body, path


def test_write_routes_agree_between_flask_and_the_json_entry_point(pair):
    client, api, runner = pair
    status, text = api.handle_json("POST", "/api/params", json.dumps({"kp": 2.5}))
    assert status == 200 and json.loads(text)["values"]["kp"] == 2.5
    assert client.get("/api/state").get_json()["values"]["kp"] == 2.5          # both see the same runner
    status, text = api.handle_json("POST", "/api/command", json.dumps({"text": "MAN 300"}))
    assert (status, json.loads(text)) == (200, {"command": "MAN 300"})
    status, text = api.handle_json("POST", "/api/fault", json.dumps({"channel": "p1", "fault": "open"}))
    assert status == 200 and json.loads(text)["faults"]["p1"] == "open"
    status, text = api.handle_json("POST", "/api/kiln/params", json.dumps({"rpm": 400}))
    assert status == 200 and json.loads(text)["controls"]["rpm"] == 400


def test_bad_input_is_a_400_with_a_message_and_changes_nothing(pair):
    _, api, runner = pair
    before = dict(runner.values)
    status, text = api.handle_json("POST", "/api/params", json.dumps({"kp": 9999}))
    assert status == 400 and "error" in json.loads(text)
    assert runner.values == before
    status, text = api.handle_json("POST", "/api/params", json.dumps({"no_such_name": 1}))
    assert status == 400
    status, text = api.handle_json("POST", "/api/control", json.dumps({"speed": 7}))
    assert status == 400 and "speed" in json.loads(text)["error"]
    status, text = api.handle_json("POST", "/api/kiln/params", json.dumps([1, 2]))
    assert status == 400


def test_unknown_route_and_wrong_method(pair):
    client, api, _ = pair
    assert api.handle("GET", "/api/nothing")[0] == 404
    assert client.get("/api/nothing").status_code == 404
    assert api.handle("GET", "/api/params")[0] == 405          # params is POST only
    assert client.get("/api/params").status_code == 405
    assert api.handle("POST", "/api/state")[0] == 405


def test_unreadable_json_and_odd_bodies_do_not_crash(pair):
    _, api, _ = pair
    assert api.handle_json("POST", "/api/command", "{not json")[0] == 200        # treated as no body
    assert api.handle_json("POST", "/api/control", "[1, 2]")[0] == 200            # not an object: no action
    assert api.handle_json("GET", "/api/state?since=abc")[0] == 200               # bad number: everything


def test_tick_advances_both_simulations(pair):
    _, api, runner = pair
    kiln = api.kiln
    runner_before, kiln_before = len(runner.history), len(kiln.history)
    api.tick(1.0)
    assert len(runner.history) > runner_before
    assert len(kiln.history) > kiln_before
