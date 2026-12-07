"""Spec loading and validation."""
import copy

import pytest

from duct_studio.server import DEFAULT_MODEL_DIR, SPEC_FILE
from duct_studio.spec import SpecError, load_spec, parse_spec

GOOD = {
    "parts": [
        {"id": "a", "kind": "round_tube", "material": "metal", "origin": [0, 0, 0], "axis": "+x",
         "length": 1000, "od": 500, "wall": 5},
        {"id": "b", "kind": "rect_tube", "material": "brick", "origin": [1000, 0, 0], "axis": "+z",
         "length": 2000, "size": [800, 600], "size_end": [500, 400], "wall": 100},
    ]
}


def mutated(**changes):
    raw = copy.deepcopy(GOOD)
    raw["parts"][0].update(changes)
    return raw


def test_starter_spec_loads():
    spec = load_spec(DEFAULT_MODEL_DIR / SPEC_FILE)
    assert {p.material for p in spec.parts} == {"metal", "brick"}
    assert spec.part("chimney").length == 38100


def test_good_spec_parses_with_default_materials():
    spec = parse_spec(copy.deepcopy(GOOD))
    assert [p.id for p in spec.parts] == ["a", "b"]
    assert spec.part("b").size_end == (500.0, 400.0)
    assert spec.part("a").od_end == 500.0  # defaults to a straight cylinder


def test_bore_sets_wall_and_must_be_smaller_than_od():
    raw = mutated()
    raw["parts"][0].pop("wall")
    raw["parts"][0]["bore"] = 400
    assert parse_spec(raw).part("a").wall == 50.0
    raw["parts"][0]["bore"] = 500
    with pytest.raises(SpecError, match="bore"):
        parse_spec(raw)


@pytest.mark.parametrize("changes, text", [
    ({"kind": "cone"}, "kind"),
    ({"material": "glass"}, "material"),
    ({"axis": "+w"}, "axis"),
    ({"length": 0}, "length"),
    ({"length": "long"}, "length"),
    ({"length": float("nan")}, "length"),
    ({"od": -5}, "od"),
    ({"wall": -1}, "wall"),
    ({"wall": 250}, "wall"),
    ({"origin": [0, 0]}, "origin"),
    ({"id": "has space"}, "id"),
    ({"id": ""}, "id"),
    ({"bore": -3}, "bore"),
])
def test_bad_part_is_rejected(changes, text):
    with pytest.raises(SpecError, match=text):
        parse_spec(mutated(**changes))


def test_duplicate_ids_rejected():
    raw = copy.deepcopy(GOOD)
    raw["parts"][1]["id"] = "a"
    with pytest.raises(SpecError, match="duplicate"):
        parse_spec(raw)


@pytest.mark.parametrize("raw", [None, [], {"parts": []}, {"parts": "x"}, {"units": "inch", "parts": GOOD["parts"]}])
def test_bad_top_level_rejected(raw):
    with pytest.raises(SpecError):
        parse_spec(raw)


def test_missing_and_bad_yaml_files(tmp_path):
    with pytest.raises(SpecError, match="cannot read"):
        load_spec(tmp_path / "nope.yaml")
    bad = tmp_path / "bad.yaml"
    bad.write_text("parts: [unclosed", encoding="utf-8")
    with pytest.raises(SpecError, match="invalid YAML"):
        load_spec(bad)
