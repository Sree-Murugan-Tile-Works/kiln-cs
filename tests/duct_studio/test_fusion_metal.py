"""The metal tunnel in the Fusion 360 script: its geometry against the viewer's, and the calls on a mocked Fusion."""
import copy
from unittest import mock

import numpy as np
import pytest

from duct_studio.fusion_export import export_data, generate_script
from duct_studio.fusion_metal import metal_data
from duct_studio.imports import build_imports
from duct_studio.server import DEFAULT_MODEL_DIR, SPEC_FILE
from duct_studio.spec import load_spec
from scan_studio.tunnel import grille_boxes, load_spec as load_tunnel, strip_boxes
from tests.duct_studio.test_fusion_export import fusion  # noqa: F401 - the mocked adsk fixture

FRAME = {"origin_mm": [0, 0, 0], "x": [-1, 0, 0], "y": [0, 0, 1], "z": [0, 1, 0]}


@pytest.fixture(scope="module")
def duct():
    return load_spec(DEFAULT_MODEL_DIR / SPEC_FILE)


@pytest.fixture
def tunnel():
    return copy.deepcopy(load_tunnel())


def world(frame, local):
    return np.array(frame["origin_mm"]) + np.array(local) @ np.column_stack([frame["x"], frame["y"], frame["z"]]).T


def prism_corners(prisms):
    return [[x, y, u] for p in prisms for x, y in p["points"] for u in (p["u0"], p["u1"])]


def message(core):
    return core.Application.get.return_value.userInterface.messageBox.call_args.args[0]


def planes_report_their_offset(design, core):
    """The script reads back where an offset plane landed; let the mocked planes answer with the offset asked for."""
    comp = design.rootComponent.occurrences.addNewComponent.return_value.component
    asked = []
    core.ValueInput.createByString.side_effect = lambda text: text
    comp.constructionPlanes.createInput.return_value.setByOffset.side_effect = lambda base, value: asked.append(value)

    def add(_):
        plane = mock.MagicMock()
        number = asked[-1].removesuffix(" mm")
        if asked[-1].endswith(" mm"):
            plane.geometry.origin.x = plane.geometry.origin.y = plane.geometry.origin.z = float(number) * 0.1
        return plane

    comp.constructionPlanes.add.side_effect = add
    return comp


def test_the_frame_is_a_proper_rotation(duct):
    frame = export_data(duct)["metal"][0]["frame"]
    assert np.linalg.det(np.column_stack([frame["x"], frame["y"], frame["z"]])) == pytest.approx(1.0)


@pytest.mark.parametrize("key", ["grille", "plates"])
def test_grille_and_plates_land_where_the_viewer_draws_them(duct, key):
    metal = export_data(duct)["metal"][0]
    placed = build_imports(duct)[0]["model"]
    viewer = np.array(placed["grille" if key == "grille" else "strips"]["positions"]).reshape(-1, 3)
    exported = world(metal["frame"], prism_corners(metal[key]))
    assert exported.min(axis=0) == pytest.approx(viewer.min(axis=0), abs=0.1)
    assert exported.max(axis=0) == pytest.approx(viewer.max(axis=0), abs=0.1)
    assert len(metal[key]) == len((grille_boxes if key == "grille" else strip_boxes)(load_tunnel()))


def test_the_shell_covers_the_viewer_shell(duct):
    metal = export_data(duct)["metal"][0]
    viewer = np.array(build_imports(duct)[0]["model"]["positions"]).reshape(-1, 3)
    first = metal["segments"][0]["outer"][0]["points"]
    corners = world(metal["frame"], [[x, y, u] for x, y in first for u in (0, metal["segments"][-1]["u1"])])
    assert corners.min(axis=0) == pytest.approx(viewer.min(axis=0), abs=0.1)
    assert corners.max(axis=0) == pytest.approx(viewer.max(axis=0), abs=0.1)


def test_segments_are_continuous_and_one_wall_thick(tunnel):
    segments = metal_data("m", "metal", tunnel, FRAME)["segments"]
    assert segments[0]["u0"] == 0 and segments[-1]["u1"] == tunnel["length"]
    for a, b in zip(segments, segments[1:]):
        assert a["u1"] == b["u0"] and a["outer"][1] == b["outer"][0] and a["inner"][1] == b["inner"][0]
    throat = next(s for s in segments if s["u0"] == 3660)
    assert not throat["loft"]
    assert throat["outer"][0] == {"type": "circle", "centre": [-23.0, -14.0], "radius": 345.0}      # X is mirrored
    assert throat["inner"][0]["radius"] == 340.0
    assert segments[0]["inner"][0]["points"][2] == [525.0, 525.0]


def test_the_slot_is_cut_through_the_top_wall_only(tunnel):
    cut, = metal_data("m", "metal", tunnel, FRAME)["slot_cuts"]
    ys = [y for _, y in cut["points"]]
    assert (cut["u0"], cut["u1"]) == (255.0, 445.0)
    assert min(ys) < 525 and max(ys) > 530 and min(ys) > 0
    assert max(abs(x) for x, _ in cut["points"]) == 525.0


def test_a_closed_hatch_is_a_cover_and_an_open_one_a_hole(tunnel):
    closed = metal_data("m", "metal", tunnel, FRAME)
    assert closed["hole"] is None
    assert closed["cover"]["shape"] == {"type": "circle", "centre": [-70.0, 2440.0], "radius": 265.0}
    assert closed["cover"]["y"] - closed["cover"]["thickness"] / 2 == 530.0                         # lies on the wall
    tunnel["access"]["closed"] = False
    opened = metal_data("m", "metal", tunnel, FRAME)
    assert opened["cover"] is None and opened["hole"]["shape"]["radius"] == 225.0


def test_taps_are_placed_along_the_tunnel(tunnel):
    start = tunnel["start_scan_y"]
    data = metal_data("m", "metal", tunnel, FRAME, {"p1": [-22, start + 100, -511], "p2": None})
    assert data["taps"] == [{"name": "P1", "u": 100.0, "point": [0.0, 0.0]}]


def test_script_builds_the_metal_duct(duct, fusion):  # noqa: F811
    run, design, core, fusion_mod = fusion
    comp = planes_report_their_offset(design, core)
    run(generate_script(duct))
    metal = export_data(duct)["metal"][0]
    names = len(duct.parts) + 4 + bool(metal["taps"])          # shell, grille, corner plates, access cover (and taps)
    assert design.rootComponent.occurrences.addNewComponent.call_count == names
    assert "failed" not in message(core) and "Metal ducts: 1." in message(core)
    operations = [c.args[-1] for c in comp.features.extrudeFeatures.createInput.call_args_list]
    assert operations.count(fusion_mod.FeatureOperations.JoinFeatureOperation) >= len(metal["grille"]) - 1
    assert len(operations) > len(metal["grille"]) + len(metal["plates"])


def test_a_failing_loft_is_reported_and_the_grille_is_still_built(duct, fusion):  # noqa: F811
    run, design, core, _ = fusion
    comp = planes_report_their_offset(design, core)
    comp.features.loftFeatures.add.side_effect = RuntimeError("boom")
    run(generate_script(duct))
    assert "metal_tunnel shell at 2860.0 mm: failed" in message(core)
    assert "grille 1: failed" not in message(core)
