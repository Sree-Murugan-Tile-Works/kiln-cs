"""Radius profiles for the wedge cases (no OpenFOAM needed)."""
import math

import pytest
import yaml

from cfd import geometry, profiles
from scan_studio.tunnel import load_spec

SPEC = load_spec()
TAPS = {"p1": [-111.4, SPEC["start_scan_y"] + 3177.1, -3.2], "p2": [101.9, SPEC["start_scan_y"] + 3676.4, -225.1]}


def test_venturi_has_the_standard_proportions():
    v = profiles.venturi_profile(diameter_m=0.2, beta=0.65)
    (_, r0), (x1, r1), (x2, r2), (x3, r3), (x4, r4), (_, r5) = v.points
    assert r0 == r1 == r4 == r5 == pytest.approx(0.1)
    assert r2 == r3 == pytest.approx(0.065)
    assert x3 - x2 == pytest.approx(0.13)                                                       # throat length = d
    assert (r1 - r2) / (x2 - x1) == pytest.approx(math.tan(math.radians(10.5)))                 # 21 degrees included
    assert (r4 - r3) / (x4 - x3) == pytest.approx(math.tan(math.radians(3.75)))                 # 7.5 degrees included


def test_venturi_taps_and_areas():
    v = profiles.venturi_profile(diameter_m=0.2, beta=0.65)
    assert v.tap1_x == pytest.approx(v.points[1][0] - 0.1)                                      # 0.5 D before the convergent
    assert v.tap2_x == pytest.approx(v.points[2][0] + 0.065)                                    # 0.5 d into the throat
    assert v.a2_m2 / v.a1_m2 == pytest.approx(0.65 ** 2)
    assert v.radius_at(v.tap2_x) == pytest.approx(0.065)


def test_radius_outside_the_profile_is_an_error():
    with pytest.raises(ValueError):
        profiles.venturi_profile().radius_at(-1.0)


def test_nozzle_profile_keeps_the_flow_area_at_every_station():
    p = profiles.nozzle_profile(SPEC, TAPS, 690.0)
    spec = geometry.spec_with_throat(SPEC, 690.0)
    for x, r in p.points[::10]:
        assert math.pi * r ** 2 == pytest.approx(geometry.inner_polygon(spec, x / geometry.MM).area * geometry.MM ** 2, rel=1e-6)
    assert p.a2_m2 == pytest.approx(math.pi / 4 * 0.69 ** 2, rel=2e-3)
    assert p.a1_m2 > p.a2_m2
    assert p.tap1_x == pytest.approx(3.1771) and p.tap2_x == pytest.approx(3.6764)


def test_wall_tap_point_sits_on_the_wedge_wall():
    v = profiles.venturi_profile()
    x, y, z = profiles.wall_tap_point(v, v.tap2_x, 2.5)
    assert z == 0.0 and y == pytest.approx(0.065 * math.cos(math.radians(2.5)))
