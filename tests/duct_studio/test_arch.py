"""Plan 5: the arch_tube part (a tunnel with a half-circle top): spec rules, mesh, edges, dimensions, Fusion export."""
import math
import sys
from unittest import mock

import numpy as np
import pytest

from duct_studio.fusion_export import export_data, generate_script
from duct_studio.geometry import build_model, build_part_mesh, dimension_table
from duct_studio.spec import SpecError, parse_spec

TUNNEL = {"id": "tun", "kind": "arch_tube", "material": "brick", "origin": [0, 0, 0], "axis": "+y",
          "length": 12230, "inside": [900, 980], "wall": 150}


def spec_of(**change):
    return parse_spec({"parts": [{**TUNNEL, **change}]})


def volume(part):
    pos = np.array(part["positions"]).reshape(-1, 3)
    idx = np.array(part["indices"]).reshape(-1, 3)
    a, b, c = pos[idx[:, 0]], pos[idx[:, 1]], pos[idx[:, 2]]
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6)


def exact_volume(width=900, height=980, wall=150, length=12230):
    def area(half, floor, spring):
        return 2 * half * (spring + floor) + math.pi * half * half / 2
    spring = height - width / 2
    return (area(width / 2 + wall, wall, spring) - area(width / 2, 0, spring)) * length


def test_spec_gives_the_outside_size_from_the_inside_size_and_wall():
    part = spec_of().parts[0]
    assert part.inside_size == (900, 980) and part.size == (1200, 1280) and part.wall == 150


@pytest.mark.parametrize("change, message", [
    ({"axis": "+z"}, "horizontally"), ({"wall": 0}, "wall"), ({"inside": [900, 400]}, "half circle"),
    ({"size": [1, 1]}, "not used"), ({"od": 5}, "not used"), ({"inside": [900]}, "list of 2"),
])
def test_bad_arch_specs_are_refused_with_a_clear_message(change, message):
    with pytest.raises(SpecError, match=message):
        spec_of(**change)


@pytest.mark.parametrize("axis", ["+x", "-x", "+y", "-y"])
def test_mesh_is_closed_and_has_the_exact_volume_in_every_direction(axis):
    part = build_model(spec_of(axis=axis))["parts"][0]
    assert volume(part) == pytest.approx(exact_volume(), rel=2e-3)        # the arc is a 36-sided polygon


def test_faces_are_named_by_world_direction_and_the_arch_is_curved():
    part = build_model(spec_of())["parts"][0]
    faces = {f["name"]: f for f in part["faces"]}
    assert set(faces) == {"outer_-z", "outer_+x", "outer_-x", "outer_arch", "inner_-z", "inner_+x", "inner_-x", "inner_arch",
                          "end_start", "end_end"}
    assert faces["outer_arch"]["planar"] is False and faces["inner_arch"]["planar"] is False
    assert faces["inner_-z"]["area_mm2"] == pytest.approx(900 * 12230)
    assert faces["inner_+x"]["area_mm2"] == pytest.approx(530 * 12230)
    assert faces["inner_arch"]["area_mm2"] == pytest.approx(math.pi * 450 * 12230, rel=2e-3)


def test_the_floor_normal_points_up_inside_and_down_outside():
    part = build_model(spec_of())["parts"][0]
    faces = {f["name"]: f for f in part["faces"]}
    assert faces["inner_-z"]["plane"]["normal"] == pytest.approx([0, 0, 1])
    assert faces["outer_-z"]["plane"]["normal"] == pytest.approx([0, 0, -1])
    assert faces["inner_+x"]["plane"]["normal"] == pytest.approx([-1, 0, 0])     # the inside face on the +x side faces -x


def test_origin_is_the_centre_of_the_start_face_at_the_inside_floor_level():
    part = build_part_mesh(spec_of().parts[0])
    pos = np.array(part["positions"]).reshape(-1, 3)
    start = pos[np.isclose(pos[:, 1], 0)]
    assert start[:, 2].min() == pytest.approx(-150) and start[:, 2].max() == pytest.approx(1130)    # floor wall below, crown wall above
    assert start[:, 0].min() == pytest.approx(-600) and start[:, 0].max() == pytest.approx(600)
    assert pos[:, 1].max() == pytest.approx(12230)


def test_edges_include_arcs_for_the_arch_ends_and_straight_lines_along_it():
    edges = {e["id"]: e for e in build_model(spec_of())["parts"][0]["edges"]}
    assert len(edges) == 24
    arc = edges["tun/edge:end_start~inner_arch"]
    assert arc["kind"] == "arc" and arc["length_mm"] == pytest.approx(math.pi * 450, rel=2e-3)
    assert edges["tun/edge:inner_+x~inner_arch"]["length_mm"] == 12230 and edges["tun/edge:inner_+x~inner_arch"]["kind"] == "line"


def test_dimensions_and_table_use_the_inside_sizes_in_mm():
    spec = spec_of()
    lines = {d["id"]: d for d in build_model(spec)["parts"][0]["dimensions"]}
    assert lines["tun/length"]["value"] == 12230 and lines["tun/width"]["value"] == 900 and lines["tun/height"]["value"] == 980
    assert lines["tun/height"]["p1"][2] - lines["tun/height"]["p0"][2] == 980
    rows = {r["name"]: r["value"] for r in dimension_table(spec)}
    assert rows["W (in)"] == 900 and rows["H (in)"] == 980 and rows["arch R (in)"] == 450 and rows["outer H"] == 1280


def test_openings_are_not_supported_in_a_round_tube():
    round_tube = {"id": "r", "kind": "round_tube", "material": "metal", "origin": [0, 0, 0], "axis": "+x", "length": 1000, "od": 500, "wall": 5}
    with pytest.raises(SpecError, match="rect_tube or an arch_tube"):
        parse_spec({"floor_z": 0, "parts": [round_tube], "openings": [{"id": "o", "part": "r", "wall": "+y", "width": 300, "height_inner": 400}]})


def test_fusion_data_has_exact_arcs_in_the_local_frame_and_inside_parameters():
    data = export_data(spec_of())
    part = data["parts"][0]
    inner = part["arch"]["inner"]
    assert [s["type"] for s in inner] == ["line", "line", "arc", "line"]
    arc = inner[2]
    assert arc["p0"] == [530, 450] and arc["mid"] == [980, 0] and arc["p1"] == [530, -450]    # local x is world up for a +y part
    assert {p["name"]: p["value_mm"] for p in data["parameters"]} == {"tun_length": 12230, "tun_in_w": 900, "tun_in_h": 980, "tun_wall": 150}


def test_fusion_script_draws_the_arch_with_arcs_and_cuts_the_inside():
    adsk, core, fusion_mod = mock.MagicMock(), mock.MagicMock(), mock.MagicMock()
    adsk.core, adsk.fusion = core, fusion_mod
    design = mock.MagicMock()
    design.userParameters.itemByName.return_value = None
    fusion_mod.Design.cast.return_value = design
    with mock.patch.dict(sys.modules, {"adsk": adsk, "adsk.core": core, "adsk.fusion": fusion_mod}):
        namespace = {"__name__": "duct_fusion360"}
        exec(compile(generate_script(spec_of()), "duct_fusion360.py", "exec"), namespace)
        namespace["run"](None)
    comp = design.rootComponent.occurrences.addNewComponent.return_value.component
    assert comp.sketches.add.return_value.sketchCurves.sketchArcs.addByThreePoints.call_count == 2    # outer and inner
    assert comp.features.extrudeFeatures.createInput.call_count == 2                                  # body and the cut
    assert "failed" not in core.Application.get.return_value.userInterface.messageBox.call_args.args[0]
