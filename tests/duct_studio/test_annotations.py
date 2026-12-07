"""Dimension annotations: validation and API."""
import copy

import pytest

from duct_studio.annotations import (ANNOTATIONS_FILE, AnnotationError, load_annotations, save_annotations,
                                     validate_annotations)

GOOD = {"annotations": [{"id": "m1", "label": "Door height", "p0": [0, 0, 0], "p1": [3, 4, 0], "note": "from floor"}]}


def test_distance_is_computed_by_the_server_and_overrides_any_sent_value():
    data = copy.deepcopy(GOOD)
    data["annotations"][0]["value_mm"] = 999
    (item,) = validate_annotations(data)
    assert item["value_mm"] == 5.0 and item["label"] == "Door height" and item["note"] == "from floor"


def test_round_trip_and_missing_file(tmp_path):
    assert load_annotations(tmp_path / ANNOTATIONS_FILE) == []
    save_annotations(tmp_path / ANNOTATIONS_FILE, validate_annotations(copy.deepcopy(GOOD)))
    assert load_annotations(tmp_path / ANNOTATIONS_FILE)[0]["p1"] == [3.0, 4.0, 0.0]


@pytest.mark.parametrize("mutate, text", [
    (lambda d: d["annotations"][0].update(id=""), "id"),
    (lambda d: d["annotations"][0].update(p1=[0, 0, 0]), "same"),
    (lambda d: d["annotations"][0].update(p0=[0, 0]), "p0"),
    (lambda d: d["annotations"][0].update(p0=[0, "a", 0]), "p0"),
    (lambda d: d["annotations"][0].update(p1=[float("inf"), 0, 0]), "p1"),
    (lambda d: d["annotations"].append(copy.deepcopy(d["annotations"][0])), "duplicate"),
    (lambda d: d["annotations"].append("x"), "mapping"),
])
def test_bad_annotations_rejected(mutate, text):
    data = copy.deepcopy(GOOD)
    mutate(data)
    with pytest.raises(AnnotationError, match=text):
        validate_annotations(data)


@pytest.mark.parametrize("data", [None, {}, {"annotations": 3}])
def test_bad_top_level(data):
    with pytest.raises(AnnotationError):
        validate_annotations(data)


def test_api(client, app):
    assert client.get("/api/annotations").get_json() == {"annotations": []}
    response = client.put("/api/annotations", json=GOOD)
    assert response.status_code == 200 and response.get_json()["annotations"][0]["value_mm"] == 5.0
    assert client.get("/api/annotations").get_json()["annotations"][0]["id"] == "m1"
    assert client.put("/api/annotations", json={"annotations": [{"id": "z", "p0": [0, 0, 0], "p1": [0, 0, 0]}]}).status_code == 400
    assert client.get("/api/annotations").get_json()["annotations"][0]["id"] == "m1"   # old data kept
    (app.config["MODEL_DIR"] / ANNOTATIONS_FILE).write_text("annotations: [", encoding="utf-8")
    assert client.get("/api/annotations").status_code == 422
