"""The brick lining (airlock) that joins the track's opening to the tunnel's side opening (chat #23 to #25)."""
import math

import numpy as np
import pytest

from duct_studio.geometry import build_model
from duct_studio.spec import load_spec
from tests.duct_studio.test_side_junction import MODEL


@pytest.fixture(scope="module")
def spec():
    return load_spec(MODEL)


@pytest.fixture(scope="module")
def sleeve_mesh(spec):
    part = next(p for p in build_model(spec)["parts"] if p["id"] == "airlock")
    return np.array(part["positions"]).reshape(-1, 3)


def test_the_lining_is_a_brick_sleeve_on_the_track_wall_running_toward_the_tunnel(spec):
    sleeve = spec.part("airlock")
    track, tunnel = spec.part("brick_track"), spec.part("tunnel")
    assert sleeve.kind == "rect_tube" and sleeve.material == "brick" and sleeve.axis == "-x"
    tunnel_outer_x = tunnel.inside_size[0] / 2 + tunnel.wall
    assert sleeve.origin[0] == tunnel_outer_x                              # starts on the face where the track touches the tunnel
    assert sleeve.origin[1] == track.origin[1]                             # centred on the track, which is centred on the hole


def test_its_inside_is_the_same_hole_as_the_openings(spec):
    sleeve = spec.part("airlock")
    opening = next(o for o in spec.openings if o.id == "tunnel_opening")
    assert sleeve.inside_size == (opening.width, opening.height_outer)     # 830 along the tunnel by 930 high
    assert sleeve.origin[2] == pytest.approx(spec.floor_z + opening.bottom + opening.height_outer / 2)


def test_it_runs_to_where_the_arch_meets_the_top_of_the_hole(spec):
    """The length joins the two selected edges: the track hole's top edge (x = 600) and the tunnel hole's top edge on the outer arch."""
    sleeve, tunnel = spec.part("airlock"), spec.part("tunnel")
    opening = next(o for o in spec.openings if o.id == "tunnel_side_opening")
    outer_radius = tunnel.inside_size[0] / 2 + tunnel.wall
    spring = tunnel.inside_size[1] - tunnel.inside_size[0] / 2            # height where the sides end and the arch starts
    rise = opening.height_inner - spring
    arch_x = math.sqrt(outer_radius ** 2 - rise ** 2)                     # outer arch surface at the top of the hole
    assert sleeve.length == pytest.approx(outer_radius - arch_x, abs=0.1)


def test_the_mesh_fills_the_gap_above_the_straight_side(sleeve_mesh):
    low, high = sleeve_mesh.min(axis=0), sleeve_mesh.max(axis=0)
    assert low[0] == pytest.approx(447.2, abs=0.1) and high[0] == pytest.approx(600, abs=0.1)
    assert low[1] == pytest.approx(30, abs=0.1)                                              # 150 brick beside the 830 hole (180 - 150)
    assert high[1] == pytest.approx(1160, abs=0.1)
    assert high[2] == pytest.approx(930 + 150, abs=0.1)                                      # the brick roof over the hole


def test_the_roof_underside_is_at_the_top_of_the_hole(sleeve_mesh):
    levels = np.unique(sleeve_mesh[:, 2].round(1))
    assert 930.0 in levels and 0.0 in levels                       # inside roof and inside floor of the 930 high passage
