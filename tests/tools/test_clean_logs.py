"""Tests for tools/clean_logs.py: flagging abnormal rows in the LabVIEW logs."""

import numpy as np

from tools import clean_logs


def make(temp, rpm, p1=130.0, p2=100.0, q=36.0):
    """Minute-spaced log dict; scalars are broadcast to the length of the longest list."""
    n = max(len(v) for v in (temp, rpm) if hasattr(v, "__len__"))

    def col(v):
        return np.array(v, dtype=float) if hasattr(v, "__len__") else np.full(n, float(v))
    time = np.datetime64("2022-01-01T00:00:00") + (np.arange(n) * 60).astype("timedelta64[s]")
    return {"time": time, "temp": col(temp), "rpm": col(rpm), "p1": col(p1), "p2": col(p2), "q": col(q)}


def test_normal_row_is_valid_and_running():
    flags = clean_logs.flag_labview(make([140.0], [400.0]))
    assert flags["valid"][0] and flags["running"][0]


def test_garbage_temperature_is_flagged():
    flags = clean_logs.flag_labview(make([-2.4e13, 140.0], [400.0, 400.0]))
    assert flags["bad_temp"].tolist() == [True, False]
    assert flags["valid"].tolist() == [False, True]


def test_minus_385_rpm_is_a_bad_value_and_fan_off():
    flags = clean_logs.flag_labview(make([140.0], [-385.0]))
    assert flags["bad_rpm"][0] and flags["fan_off"][0] and not flags["running"][0]


def test_nan_q_is_flagged():
    flags = clean_logs.flag_labview(make([140.0], [400.0], q=np.nan))
    assert flags["bad_q"][0] and not flags["valid"][0]


def test_fan_off_but_valid_is_not_running():
    flags = clean_logs.flag_labview(make([140.0], [20.0]))
    assert flags["valid"][0] and flags["fan_off"][0] and not flags["running"][0]


def test_cold_flue_is_not_running():
    flags = clean_logs.flag_labview(make([50.0], [400.0]))
    assert flags["cold"][0] and flags["valid"][0] and not flags["running"][0]


def test_thresholds_are_adjustable():
    flags = clean_logs.flag_labview(make([50.0], [400.0]), clean_logs.Thresholds(running_min_temp=40))
    assert flags["running"][0]


def test_stuck_mask_marks_only_long_runs():
    values = np.array([1, 2, 2, 2, 3, 4, 4, 4, 4, 4, 5], dtype=float)
    mask = clean_logs.stuck_mask(values, 4)
    assert mask.tolist() == [False] * 5 + [True] * 5 + [False]


def test_stuck_mask_ignores_nan_and_short_input():
    assert not clean_logs.stuck_mask(np.full(10, np.nan), 3).any()
    assert not clean_logs.stuck_mask(np.array([1.0]), 3).any()


def test_stuck_temperature_flagged_but_steady_rpm_is_not():
    n = 130
    temp = np.full(n, 140.0)                     # frozen sensor
    flags = clean_logs.flag_labview(make(temp, np.full(n, 400.0)))   # rpm is steady too
    assert flags["stuck"].all() and not flags["bad_rpm"].any()
    varying = np.linspace(130, 150, n)
    healthy = make(varying, np.full(n, 400.0), p1=varying, p2=varying - 30)
    assert not clean_logs.flag_labview(healthy)["stuck"].any()


def test_stuck_not_flagged_while_fan_is_off():
    n = 130
    flags = clean_logs.flag_labview(make(np.full(n, 25.0), np.full(n, -385.0)))
    assert not flags["stuck"].any()


def test_segments_joins_small_gaps_and_drops_short_stretches():
    time = np.datetime64("2022-01-01T00:00:00") + (np.arange(300) * 60).astype("timedelta64[s]")
    mask = np.zeros(300, dtype=bool)
    mask[10:100] = True
    mask[103:150] = True        # 3 minute break: joined with the stretch before
    mask[200:205] = True        # 5 minutes: shorter than the 60 minute minimum
    result = clean_logs.segments(mask, time, min_minutes=60)
    assert len(result) == 1
    assert result[0][0] == time[10] and result[0][1] == time[149] and result[0][2] == 140


def test_segments_empty_mask():
    time = np.datetime64("2022-01-01T00:00:00") + np.arange(5).astype("timedelta64[m]")
    assert clean_logs.segments(np.zeros(5, dtype=bool), time) == []


def test_summarise_by_year_percentages():
    data = make([140.0, 140.0], [400.0, 20.0])
    rows = clean_logs.summarise_by_year(data, clean_logs.flag_labview(data))
    assert rows[0]["year"] == 2022 and rows[0]["rows"] == 2
    assert rows[0]["fan_off"] == 50.0 and rows[0]["running"] == 50.0
