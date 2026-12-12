"""Tests for `tools/flow_compare.py`: the geometry-based formula, the lookup tables, and the comparison with the legacy value.

They use made-up operating points, not the old logs (which are git-ignored), so they run anywhere.
"""

import math

import numpy as np
import pytest

from tools import flow_compare as fc
from tools.legacy_flow import legacy_flow

R = fc.REFERENCE_P1_PA


def test_geometry_flow_matches_the_incompressible_form_at_these_pressures():
    const = fc.GEOMETRY_CONSTANTS
    temp, dp = 139.0, 27.0
    rho = (101325 + R) * const["molar_mass"] / (8.314462618 * (temp + 273))
    approach = 1 / math.sqrt(1 - (const["a2"] / const["a1"]) ** 2)
    expected = const["c"] * const["a2"] * approach * math.sqrt(2 * dp / rho)
    assert fc.geometry_flow(temp, R, R - dp) == pytest.approx(expected, rel=2e-3)


def test_legacy_over_geometry_is_a_constant_over_pressure_and_temperature():
    dp = np.linspace(10, 70, 25)
    ratios = [legacy_flow(t, R, R - dp) / fc.geometry_flow(t, R, R - dp) for t in (80.0, 139.0, 260.0)]
    for ratio in ratios:
        assert ratio == pytest.approx(ratios[0][0], rel=2e-3)        # the same constant everywhere, about 15.8
    assert 15.5 < ratios[0][0] < 16.1


def test_geometry_flow_is_nan_where_there_is_no_real_result():
    assert math.isnan(fc.geometry_flow(139.0, 100.0, 120.0))         # P2 above P1: the ratio is above 1
    assert math.isnan(fc.geometry_flow(139.0, -101325.0, 0.0))       # zero absolute pressure
    assert fc.geometry_flow(np.array([139.0, 139.0]), np.array([131.0, 100.0]), np.array([100.0, 120.0])).shape == (2,)


def test_tables_have_the_documented_layout_and_g_is_one_at_140():
    tables = fc.build_tables(fc.geometry_flow)
    assert tables["dp"] == list(fc.DP_POINTS) and tables["t"] == list(fc.T_POINTS)
    assert tables["g"][1] == 1.0
    assert tables["h"] == sorted(tables["h"])                        # flow rises with the pressure drop


def test_legacy_table_reproduces_the_documented_backup_values():
    h = fc.build_tables(lambda *a: legacy_flow(*a), decimals=2)["h"]
    assert h[0] == pytest.approx(22.47, abs=0.02) and h[4] == pytest.approx(31.78, abs=0.02) and h[-1] == pytest.approx(59.44, abs=0.02)


def test_scaled_geometry_table_equals_the_legacy_table():
    old = fc.build_tables(lambda *a: legacy_flow(*a), decimals=2)
    factor = fc.unit_factor(np.array([139.0] * 5), np.full(5, R), R - np.array([15.0, 20.0, 27.0, 35.0, 45.0]))
    new = fc.build_tables(fc.geometry_flow, scale=factor, decimals=2)
    assert np.allclose(new["h"], old["h"], atol=0.03)


def test_table_flow_interpolates_and_holds_the_end_values():
    tables = {"dp": [10.0, 20.0], "h": [1.0, 3.0], "t": [100.0, 200.0], "g": [0.9, 1.1]}
    assert fc.table_flow(15.0, 150.0, tables) == pytest.approx(2.0 * 1.0)
    assert fc.table_flow(5.0, 150.0, tables) == pytest.approx(1.0 * 1.0)         # below the table: the end value, no extrapolation
    assert fc.table_flow(99.0, 999.0, tables) == pytest.approx(3.0 * 1.1)


def test_replay_error_is_small_inside_the_table_and_ignores_minutes_outside():
    rng = np.random.default_rng(0)
    dp = rng.uniform(12, 60, 500)
    temp = rng.uniform(100, 180, 500)
    tables = fc.build_tables(fc.geometry_flow)
    inside = fc.replay_error(fc.geometry_flow, tables, temp, np.full(500, R), R - dp)
    assert inside["minutes"] == 500 and inside["worst_pct"] < 0.5
    temp_outside = np.concatenate([temp, [300.0]])                    # one minute hotter than the table covers
    mixed = fc.replay_error(fc.geometry_flow, tables, temp_outside, np.full(501, R), np.append(R - dp, R - 30))
    assert mixed["minutes"] == 500
