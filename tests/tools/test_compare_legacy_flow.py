"""Tests for tools/legacy_flow.py and tools/compare_legacy_flow.py."""

import math

import numpy as np
import pytest

from tools import compare_legacy_flow as cmp
from tools.legacy_flow import legacy_flow


def test_legacy_flow_matches_labview_front_panel_example():
    # LV_Flow_calc.vi front panel (17-03-2026): T 130.383, P1 119.2, P2 87 showed Q Aver 40.3317.
    # The panel averages q but shows instantaneous pressures, so allow 2 %.
    assert legacy_flow(130.383, 119.2, 87.0) == pytest.approx(40.3317, rel=0.02)


def test_legacy_flow_golden_value():
    # Pins the reconstruction itself, to the digits, so an accidental edit is caught.
    assert legacy_flow(130.383, 119.2, 87.0) == pytest.approx(39.849566621554175, rel=1e-12)


def test_legacy_flow_adds_atmosphere_before_taking_the_ratio():
    gauge_only = legacy_flow(140.0, 130.0, 100.0, atmosphere_pa=0.0)
    with_atmosphere = legacy_flow(140.0, 130.0, 100.0)
    assert with_atmosphere < gauge_only / 10        # ratio near 1 gives a much smaller term


def test_legacy_flow_increases_with_pressure_drop():
    low, high = legacy_flow(140.0, 120.0, 100.0), legacy_flow(140.0, 140.0, 100.0)
    assert high > low > 0


def test_legacy_flow_array_input_and_nan_for_invalid_rows():
    result = legacy_flow(np.array([140.0, 140.0, 140.0, 140.0]),
                         np.array([130.0, 0.0, 100.0, -200000.0]),
                         np.array([100.0, 100.0, 130.0, 0.0]))
    assert result[0] > 0
    assert np.isnan(result[1]) and np.isnan(result[2]) and np.isnan(result[3])


def test_legacy_flow_equal_pressures_give_zero_flow():
    assert legacy_flow(140.0, 100.0, 100.0) == pytest.approx(0.0, abs=1e-9)


def test_score_perfect_match():
    q = np.array([30.0, 40.0, 50.0])
    result = cmp.score(q * 2, q)
    assert result["median_ratio"] == pytest.approx(2.0)
    assert result["rms_log_error"] == pytest.approx(0.0, abs=1e-12)


def test_score_ignores_nan_and_non_positive():
    result = cmp.score(np.array([1.0, np.nan, 3.0, 0.0]), np.array([1.0, 2.0, np.nan, 1.0]))
    assert result["rows"] == 1


def test_score_too_few_rows_is_nan_not_an_error():
    assert math.isnan(cmp.score(np.array([1.0]), np.array([1.0]))["median_ratio"])


def test_find_scale_changes_detects_step_both_ways():
    days = np.repeat(np.arange(6), 100)
    time = np.datetime64("2021-01-01T00:00:00") + (days * 86400 + np.tile(np.arange(100) * 60, 6)).astype("timedelta64[s]")
    ratio = np.where(days < 3, 1.0, 25.0)
    assert cmp.find_scale_changes(time, ratio) == [np.datetime64("2021-01-04")]
    assert cmp.find_scale_changes(time, 1 / ratio) == [np.datetime64("2021-01-04")]


def test_find_scale_changes_none_for_steady_ratio():
    time = np.datetime64("2021-01-01T00:00:00") + (np.arange(300) * 60 * 60).astype("timedelta64[s]")
    assert cmp.find_scale_changes(time, np.full(300, 1.0)) == []


def test_repo_calc_pv_series_nan_where_calc_pv_raises():
    # p2 above p1 (including 0 Pa against 50 Pa) gives a negative term under the root and raises.
    out = cmp.repo_calc_pv_series([140.0, 140.0, 140.0], [130.0, 0.0, 100.0], [100.0, 50.0, 130.0])
    assert out[0] > 0 and np.isnan(out[1]) and np.isnan(out[2])
