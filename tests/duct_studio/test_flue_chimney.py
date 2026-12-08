"""The brick flue after the metal duct and the tapered brick chimney (owner, chat #26)."""
import numpy as np
import pytest

from duct_studio.geometry import build_model
from duct_studio.spec import load_spec
from tests.duct_studio.test_side_junction import MODEL


@pytest.fixture(scope="module")
def spec():
    return load_spec(MODEL)


def test_the_flue_runs_9100_on_from_the_end_of_the_metal_duct(spec):
    flue, tunnel, metal = spec.part("brick_flue"), spec.part("tunnel"), spec.imports[0]
    assert flue.material == "brick" and flue.length == 9100 and flue.axis == "+y"
    assert flue.origin[1] == tunnel.origin[1] + tunnel.length + 6000          # the metal duct is 6000 long
    assert metal.part == "tunnel" and flue.origin[2] == spec.floor_z                 # floor level, like the brick tunnel


def test_the_flue_has_the_same_arch_profile_as_the_brick_tunnel(spec):
    flue, tunnel = spec.part("brick_flue"), spec.part("tunnel")
    assert flue.kind == "arch_tube" and flue.inside_size == tunnel.inside_size == (900, 980) and flue.wall == tunnel.wall


def test_the_chimney_is_a_tapered_vertical_brick_square(spec):
    chimney, flue = spec.part("brick_chimney"), spec.part("brick_flue")
    assert chimney.material == "brick" and chimney.axis == "+z"
    assert chimney.inside_size == (1060, 1060) and chimney.inside_size_end == (1000, 1000)
    assert chimney.length == 38100
    flue_end = flue.origin[1] + flue.length
    assert chimney.origin[1] - chimney.size[0] / 2 == pytest.approx(flue_end)        # its outer wall starts where the flue ends


def test_the_chimney_mesh_narrows_to_the_top(spec):
    part = next(p for p in build_model(spec)["parts"] if p["id"] == "brick_chimney")
    pos = np.array(part["positions"]).reshape(-1, 3)
    base, top = pos[pos[:, 2] < 1], pos[pos[:, 2] > 38000]
    assert np.ptp(base[:, 0]) == pytest.approx(1360) and np.ptp(top[:, 0]) == pytest.approx(1300)
