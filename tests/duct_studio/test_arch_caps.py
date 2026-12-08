"""Plan 5, stage J4: a closed end (solid cap) on an arch_tube."""
import math

import numpy as np
import pytest

from duct_studio.fusion_export import export_data, generate_script
from duct_studio.geometry import build_model
from duct_studio.spec import SpecError, parse_spec

TUNNEL = {"id": "tun", "kind": "arch_tube", "material": "brick", "origin": [0, 0, 0], "axis": "+y",
          "length": 12230, "inside": [900, 980], "wall": 150}
INSIDE_AREA = 900 * 530 + math.pi * 450 ** 2 / 2


def part_of(**change):
    return build_model(parse_spec({"parts": [{**TUNNEL, **change}]}))["parts"][0]


def volume(part):
    pos = np.array(part["positions"]).reshape(-1, 3)
    idx = np.array(part["indices"]).reshape(-1, 3)
    a, b, c = pos[idx[:, 0]], pos[idx[:, 1]], pos[idx[:, 2]]
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6)


def test_a_closed_start_adds_one_wall_of_solid_and_an_inside_cap_face():
    open_part, closed = part_of(), part_of(closed_start=True)
    assert volume(closed) - volume(open_part) == pytest.approx(INSIDE_AREA * 150, rel=2e-3)
    faces = {f["name"]: f for f in closed["faces"]}
    assert "cap_start" in faces and "cap_end" not in faces
    assert faces["cap_start"]["area_mm2"] == pytest.approx(INSIDE_AREA, rel=2e-3)
    assert faces["cap_start"]["plane"]["normal"] == pytest.approx([0, 1, 0])            # looks into the tunnel
    assert faces["cap_start"]["centroid"][1] == pytest.approx(150)
    assert faces["end_start"]["area_mm2"] == pytest.approx(1200 * 680 + math.pi * 600 ** 2 / 2, rel=2e-3)   # the whole outline, no hole
    assert faces["end_start"]["plane"]["normal"] == pytest.approx([0, -1, 0])


def test_both_ends_can_be_closed():
    both = part_of(closed_start=True, closed_end=True)
    assert volume(both) - volume(part_of()) == pytest.approx(2 * INSIDE_AREA * 150, rel=2e-3)
    assert {"cap_start", "cap_end"} <= {f["name"] for f in both["faces"]}


@pytest.mark.parametrize("change, message", [({"closed_start": "yes"}, "true or false"), ({"length": 200, "closed_start": True, "closed_end": True}, "no tunnel")])
def test_spec_rules_for_closed_ends(change, message):
    with pytest.raises(SpecError, match=message):
        parse_spec({"parts": [{**TUNNEL, **change}]})


def test_only_an_arch_tube_has_closed_ends():
    with pytest.raises(SpecError, match="only an arch_tube"):
        parse_spec({"parts": [{"id": "r", "kind": "round_tube", "material": "metal", "origin": [0, 0, 0], "axis": "+x", "length": 1000, "od": 500, "wall": 5, "closed_start": True}]})


def test_a_hole_may_not_reach_into_a_cap():
    raw = {"parts": [{**TUNNEL, "closed_start": True}],
           "openings": [{"id": "h", "part": "tun", "wall": "+x", "width": 300, "center": 200, "height_inner": 400}]}
    with pytest.raises(ValueError, match="closed ends"):
        build_model(parse_spec(raw))


def test_fusion_voids_only_the_inside_between_the_caps():
    spec = parse_spec({"parts": [{**TUNNEL, "closed_start": True}]})
    data = export_data(spec)["parts"][0]
    assert data["closed_start"] is True and data["closed_end"] is False
    script = generate_script(spec)
    assert "{caps} * {wall_name}" in script and "offset_plane(component, wall_name)" in script
