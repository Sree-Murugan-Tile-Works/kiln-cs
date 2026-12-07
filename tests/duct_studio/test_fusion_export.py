"""Stage 9: the Fusion 360 script, checked against a mock of the Fusion API, and the OBJ export."""
import json
import sys
from unittest import mock

import numpy as np
import pytest

from duct_studio.fusion_export import export_data, generate_script, local_frame, parameter_name
from duct_studio.geometry import build_model, build_part_mesh
from duct_studio.mesh_export import to_obj
from duct_studio.server import SPEC_FILE
from duct_studio.spec import AXES, load_spec, parse_spec
from tests.duct_studio.conftest import SAMPLE_SPEC


@pytest.fixture(scope="module")
def spec():
    return load_spec(SAMPLE_SPEC)


SKETCH = {"id": "s1", "name": "Door", "face": "flue/outer_-y", "note": "",
          "shapes": [{"type": "rect", "a": -300, "b": -200, "w": 600, "h": 400},
                     {"type": "circle", "a": 0, "b": 0, "r": 100},
                     {"type": "line", "a1": 0, "b1": 0, "a2": 50, "b2": 50},
                     {"type": "polyline", "points": [[0, 0], [10, 0], [10, 10]]}]}


def rotation(frame):
    return np.column_stack([frame["x"], frame["y"], frame["z"]])


@pytest.mark.parametrize("axis", sorted(AXES))
def test_every_frame_is_a_proper_rotation(axis):
    part = parse_spec({"parts": [{"id": "p", "kind": "rect_tube", "material": "metal", "origin": [1, 2, 3],
                                  "axis": axis, "length": 100, "size": [20, 10], "wall": 2}]}).parts[0]
    matrix = rotation(local_frame(part))
    assert np.linalg.det(matrix) == pytest.approx(1.0)
    assert matrix.T @ matrix == pytest.approx(np.eye(3))
    assert matrix[:, 2] == pytest.approx(AXES[axis][0])            # local +Z becomes the part axis


def test_frames_put_the_local_box_exactly_where_the_viewer_mesh_is(spec):
    """Build-along-Z plus the exported frame must reproduce the bounding box of the viewer's mesh."""
    data = export_data(spec)
    for part, exported in zip(spec.parts, data["parts"]):
        if part.kind == "round_tube":
            half = [max(part.od, part.od_end) / 2] * 2
        else:
            half = [max(part.size[0], part.size_end[0]) / 2, max(part.size[1], part.size_end[1]) / 2]
        corners = np.array([[sx * half[0], sy * half[1], z] for sx in (-1, 1) for sy in (-1, 1) for z in (0, part.length)])
        world = np.array(exported["frame"]["origin_mm"]) + corners @ rotation(exported["frame"]).T
        mesh = np.array(build_part_mesh(part)["positions"]).reshape(-1, 3)
        assert world.min(axis=0) == pytest.approx(mesh.min(axis=0), abs=0.05), part.id
        assert world.max(axis=0) == pytest.approx(mesh.max(axis=0), abs=0.05), part.id


def test_parameters_cover_every_dimension(spec):
    params = {p["name"]: p["value_mm"] for p in export_data(spec)["parameters"]}
    assert params["chimney_length"] == 38100 and params["chimney_w"] == 1984 and params["chimney_w_end"] == 1374
    assert params["chimney_wall"] == 230 and params["duct_1_od"] == 1250 and params["plate_wall"] == 262.5
    assert "duct_1_od_end" not in params and "flue_w_end" not in params     # not tapered: no end parameters


def test_parameter_names_are_cleaned_and_clashes_are_refused():
    assert parameter_name("duct-1") == "duct_1" and parameter_name("1st") == "_1st"
    raw = {"parts": [{"id": i, "kind": "round_tube", "material": "metal", "origin": [0, 0, 0], "axis": "+x",
                      "length": 1, "od": 5, "wall": 1} for i in ("a-b", "a_b")]}
    with pytest.raises(ValueError, match="clash"):
        export_data(parse_spec(raw))


def test_sketches_are_exported_on_their_face_plane_and_stale_ones_dropped(spec):
    stale = {**SKETCH, "id": "s2", "name": "Gone", "face": "ghost/outer"}
    curved = {**SKETCH, "id": "s3", "name": "Curved", "face": "duct_1/outer"}
    data = export_data(spec, [SKETCH, stale, curved])
    assert [s["name"] for s in data["sketches"]] == ["Door"]
    frame = data["sketches"][0]["frame"]
    assert frame["z"] == pytest.approx([0, -1, 0])                    # the -y wall faces -y
    assert np.linalg.det(rotation(frame)) == pytest.approx(1.0)
    assert data["sketches"][0]["shapes"] == SKETCH["shapes"]


def test_script_compiles_and_embeds_the_data(spec):
    script = generate_script(spec, [SKETCH])
    compile(script, "duct_fusion360.py", "exec")
    assert "@@DATA@@" not in script
    start = script.index("DATA = json.loads(r'''") + len("DATA = json.loads(r'''")
    embedded = json.loads(script[start:script.index("''')", start)])
    assert embedded == json.loads(json.dumps(export_data(spec, [SKETCH])))


@pytest.fixture
def fusion():
    """Run the generated script against mocked `adsk` modules and hand back the mocks."""
    adsk, core, fusion_mod = mock.MagicMock(), mock.MagicMock(), mock.MagicMock()
    adsk.core, adsk.fusion = core, fusion_mod
    design = mock.MagicMock()
    design.userParameters.itemByName.return_value = None
    fusion_mod.Design.cast.return_value = design
    modules = {"adsk": adsk, "adsk.core": core, "adsk.fusion": fusion_mod}

    def run(script):
        with mock.patch.dict(sys.modules, modules):
            namespace = {"__name__": "duct_fusion360"}
            exec(compile(script, "duct_fusion360.py", "exec"), namespace)
            namespace["run"](None)
        return namespace

    return run, design, core, fusion_mod


def test_script_builds_every_part_and_sketch(fusion, spec):
    run, design, core, fusion_mod = fusion
    run(generate_script(spec, [SKETCH]))
    root = design.rootComponent
    assert root.occurrences.addNewComponent.call_count == len(spec.parts) + 1          # six parts and one sketch
    assert design.userParameters.add.call_count == len(export_data(spec)["parameters"])
    names = [call.args[0] for call in design.userParameters.add.call_args_list]
    assert "chimney_length" in names and "duct_1_od" in names
    comp = root.occurrences.addNewComponent.return_value.component
    # 5 straight hollow parts: outer extrude + inner cut each; the chimney is tapered: two lofts
    assert comp.features.extrudeFeatures.createInput.call_count == 10
    assert comp.features.loftFeatures.createInput.call_count == 2
    operations = [c.args[0] for c in comp.features.loftFeatures.createInput.call_args_list]
    assert operations == [fusion_mod.FeatureOperations.NewBodyFeatureOperation, fusion_mod.FeatureOperations.CutFeatureOperation]
    assert comp.sketches.add.call_count >= 12                                          # sections plus the user sketch
    ui = core.Application.get.return_value.userInterface
    message = ui.messageBox.call_args.args[0]
    assert "6 parts, 1 sketches" in message and "failed" not in message


def test_script_places_components_with_the_exported_frames(fusion, spec):
    run, design, core, _ = fusion
    run(generate_script(spec))
    calls = core.Matrix3D.create.return_value.setWithCoordinateSystem.call_args_list
    assert len(calls) == len(spec.parts)
    frames = export_data(spec)["parts"]
    vectors = core.Vector3D.create.call_args_list
    for i, exported in enumerate(frames):
        got = [list(v.args) for v in vectors[3 * i:3 * i + 3]]
        assert got == [exported["frame"]["x"], exported["frame"]["y"], exported["frame"]["z"]]
    # Point3D.create returns a mock, so check the arguments it was created with
    chimney_point = [c for c in core.Point3D.create.call_args_list if c.args == pytest.approx((1469.8, 0.0, 0.0))]
    assert chimney_point, "chimney origin should be passed in centimetres (14698 mm = 1469.8 cm)"


def test_one_failing_part_is_reported_and_the_rest_are_still_built(fusion, spec):
    run, design, core, _ = fusion
    root = design.rootComponent
    root.occurrences.addNewComponent.side_effect = [RuntimeError("boom")] + [mock.MagicMock() for _ in range(10)]
    run(generate_script(spec))
    message = core.Application.get.return_value.userInterface.messageBox.call_args.args[0]
    assert "flue: failed" in message and "boom" in message
    assert root.occurrences.addNewComponent.call_count == len(spec.parts)


def test_no_design_open_is_handled(fusion, spec):
    run, design, core, fusion_mod = fusion
    fusion_mod.Design.cast.return_value = None
    run(generate_script(spec))
    assert "Open a design first" in core.Application.get.return_value.userInterface.messageBox.call_args.args[0]


def test_existing_parameters_are_updated_not_duplicated(fusion, spec):
    run, design, *_ = fusion
    existing = mock.MagicMock()
    design.userParameters.itemByName.return_value = existing
    run(generate_script(spec))
    design.userParameters.add.assert_not_called()
    assert existing.expression == "230.0 mm"      # the last parameter written (chimney_wall)


def test_fusion_endpoint_returns_a_downloadable_script(client):
    response = client.get("/api/export/fusion")
    assert response.status_code == 200 and "duct_fusion360.py" in response.headers["Content-Disposition"]
    compile(response.get_data(as_text=True), "x", "exec")


def test_fusion_endpoint_includes_saved_sketches_and_reports_bad_specs(client, app):
    client.put("/api/sketches", json={"sketches": [SKETCH]})
    assert '"Door"' in client.get("/api/export/fusion").get_data(as_text=True)
    (app.config["MODEL_DIR"] / SPEC_FILE).write_text("parts: 5", encoding="utf-8")
    assert client.get("/api/export/fusion").status_code == 422
    assert client.get("/api/export/mesh.obj").status_code == 422


def test_obj_has_every_vertex_and_triangle_with_valid_indices(spec):
    model = build_model(spec)
    obj = to_obj(model)
    lines = obj.splitlines()
    v = sum(1 for line in lines if line.startswith("v "))
    f = [line for line in lines if line.startswith("f ")]
    assert v == sum(len(p["positions"]) // 3 for p in model["parts"])
    assert len(f) == sum(len(p["indices"]) // 3 for p in model["parts"])
    highest = max(int(token.split("//")[0]) for line in f for token in line.split()[1:])
    assert highest == v
    assert sum(1 for line in lines if line.startswith("o ")) == len(spec.parts)
    assert "g chimney/outer_-y" in lines and "g duct_1/inner" in lines


def test_obj_endpoint(client):
    response = client.get("/api/export/mesh.obj")
    assert response.status_code == 200 and "duct.obj" in response.headers["Content-Disposition"]
    assert response.get_data(as_text=True).startswith("# Kiln exhaust duct")


def test_export_links_are_in_the_page(page):
    assert page.locator("a[href='/api/export/fusion']").is_visible()
    assert page.locator("a[href='/api/export/mesh.obj']").is_visible()
