"""Sketch validation, storage and API."""
import copy

import pytest
import yaml

from duct_studio.sketches import SKETCHES_FILE, SketchError, load_sketches, save_sketches, validate_sketches

GOOD = {"sketches": [{
    "id": "s1", "name": "Door", "face": "chimney/outer_-y", "note": "inspection door",
    "shapes": [
        {"type": "rect", "a": -300, "b": 1000, "w": 600, "h": 800},
        {"type": "circle", "a": 0, "b": 0, "r": 150},
        {"type": "line", "a1": 0, "b1": 0, "a2": 100, "b2": 50},
        {"type": "polyline", "points": [[0, 0], [10, 10], [20, 0]]},
    ]}]}


def test_good_sketches_round_trip_through_yaml(tmp_path):
    path = tmp_path / SKETCHES_FILE
    save_sketches(path, validate_sketches(copy.deepcopy(GOOD)))
    assert load_sketches(path) == GOOD["sketches"]
    assert yaml.safe_load(path.read_text(encoding="utf-8"))["sketches"][0]["id"] == "s1"
    assert not path.with_suffix(".tmp").exists()


def test_missing_file_means_no_sketches(tmp_path):
    assert load_sketches(tmp_path / "nothing.yaml") == []


@pytest.mark.parametrize("mutate, text", [
    (lambda d: d["sketches"][0].update(id=""), "id"),
    (lambda d: d["sketches"][0].update(face="nofaceslash"), "face"),
    (lambda d: d["sketches"][0]["shapes"][0].update(w=0), r"\.w"),
    (lambda d: d["sketches"][0]["shapes"][0].update(h=-5), r"\.h"),
    (lambda d: d["sketches"][0]["shapes"][1].update(r=0), r"\.r"),
    (lambda d: d["sketches"][0]["shapes"][1].update(a="x"), r"\.a"),
    (lambda d: d["sketches"][0]["shapes"][1].update(b=float("nan")), r"\.b"),
    (lambda d: d["sketches"][0]["shapes"][2].pop("a2"), "a2"),
    (lambda d: d["sketches"][0]["shapes"][3].update(points=[[0, 0]]), "at least 2"),
    (lambda d: d["sketches"][0]["shapes"][3].update(points=[[0, 0], [1]]), "expected"),
    (lambda d: d["sketches"][0]["shapes"].append({"type": "spline"}), "type"),
    (lambda d: d["sketches"].append(copy.deepcopy(d["sketches"][0])), "duplicate"),
    (lambda d: d["sketches"][0].update(shapes="x"), "shapes"),
])
def test_bad_sketches_are_rejected(mutate, text):
    data = copy.deepcopy(GOOD)
    mutate(data)
    with pytest.raises(SketchError, match=text):
        validate_sketches(data)


@pytest.mark.parametrize("data", [None, [], {}, {"sketches": "x"}])
def test_bad_top_level_is_rejected(data):
    with pytest.raises(SketchError):
        validate_sketches(data)


def test_api_saves_and_returns_sketches(client, app):
    assert client.get("/api/sketches").get_json() == {"sketches": []}
    response = client.put("/api/sketches", json=GOOD)
    assert response.status_code == 200
    assert (app.config["MODEL_DIR"] / SKETCHES_FILE).exists()
    assert client.get("/api/sketches").get_json() == GOOD


def test_api_rejects_bad_payload_and_keeps_the_old_file(client, app):
    client.put("/api/sketches", json=GOOD)
    bad = copy.deepcopy(GOOD)
    bad["sketches"][0]["shapes"][0]["w"] = -1
    response = client.put("/api/sketches", json=bad)
    assert response.status_code == 400 and "w" in response.get_json()["error"]
    assert client.put("/api/sketches", data="not json", content_type="text/plain").status_code == 400
    assert client.get("/api/sketches").get_json() == GOOD


def test_api_reports_a_corrupt_file(client, app):
    (app.config["MODEL_DIR"] / SKETCHES_FILE).write_text("sketches: [", encoding="utf-8")
    assert client.get("/api/sketches").status_code == 422
