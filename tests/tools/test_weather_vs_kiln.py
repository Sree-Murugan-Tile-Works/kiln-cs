"""Tests for tools/weather_vs_kiln.py."""

import sqlite3

import numpy as np
import pytest

from tools import weather_vs_kiln as wk


def make_data(hours, rows_per_hour=60):
    n = hours * rows_per_hour
    time = np.datetime64("2022-03-01T00:00:00") + (np.arange(n) * 60).astype("timedelta64[s]")
    return {"time": time, "temp": np.full(n, 140.0), "q": np.full(n, 36.0),
            "rpm": np.full(n, 350.0), "p1": np.full(n, 130.0), "p2": np.full(n, 100.0)}


def test_hourly_aggregate_means_and_dp():
    data = make_data(3)
    data["rpm"][:60] = 300.0
    out = wk.hourly_aggregate(data, np.ones(len(data["time"]), dtype=bool))
    assert len(out["hour"]) == 3
    assert out["rpm"].tolist() == [300.0, 350.0, 350.0]
    assert out["dp"].tolist() == [30.0, 30.0, 30.0]


def test_hourly_aggregate_drops_hours_with_too_few_rows():
    data = make_data(2)
    mask = np.ones(len(data["time"]), dtype=bool)
    mask[:30] = False                                    # first hour keeps only 30 rows
    out = wk.hourly_aggregate(data, mask, min_rows=45)
    assert out["hour"].tolist() == [np.datetime64("2022-03-01T01")]


def test_hourly_aggregate_empty_mask():
    data = make_data(2)
    out = wk.hourly_aggregate(data, np.zeros(len(data["time"]), dtype=bool))
    assert len(out["hour"]) == 0


def test_load_weather_reads_rows_and_turns_null_into_nan(tmp_path):
    db = tmp_path / "w.db"
    with sqlite3.connect(db) as conn:
        cols = ", ".join(f"{c} REAL" for c in wk.WEATHER_COLUMNS)
        conn.execute(f"CREATE TABLE weather_hourly (timestamp TEXT, model TEXT, {cols})")
        conn.execute("INSERT INTO weather_hourly (timestamp, model, temperature_2m) "
                     "VALUES ('2022-03-01T00:00', 'era5', 25.5)")
        conn.execute("INSERT INTO weather_hourly (timestamp, model, temperature_2m) "
                     "VALUES ('2022-03-01T00:00', 'era5_land', 99)")
    weather = wk.load_weather(db)
    assert weather["hour"].tolist() == [np.datetime64("2022-03-01T00")]
    assert weather["temperature_2m"].tolist() == [25.5]
    assert np.isnan(weather["wind_speed_10m"][0])


def test_load_weather_missing_database_raises_and_creates_nothing(tmp_path):
    with pytest.raises(FileNotFoundError):
        wk.load_weather(tmp_path / "none.db")
    assert not (tmp_path / "none.db").exists()


def test_join_hours_keeps_only_hours_with_weather():
    kiln = {"hour": np.array(["2022-03-01T00", "2022-03-01T01", "2022-03-01T05"], dtype="datetime64[h]"),
            "rpm": np.array([1.0, 2.0, 3.0])}
    weather = {"hour": np.array(["2022-03-01T00", "2022-03-01T01"], dtype="datetime64[h]")}
    for name in wk.WEATHER_COLUMNS:
        weather[name] = np.array([10.0, 20.0])
    joined = wk.join_hours(kiln, weather)
    assert joined["rpm"].tolist() == [1.0, 2.0]
    assert joined["temperature_2m"].tolist() == [10.0, 20.0]


def test_demean_by_group():
    out = wk.demean_by(np.array([1.0, 3.0, 10.0, 20.0]), np.array([0, 0, 1, 1]))
    assert out.tolist() == [-1.0, 1.0, -5.0, 5.0]


def test_pearson_perfect_none_and_too_few():
    x = np.arange(200, dtype=float)
    assert wk.pearson(x, 2 * x + 1) == pytest.approx(1.0)
    assert wk.pearson(x, -x) == pytest.approx(-1.0)
    assert np.isnan(wk.pearson(x, np.ones(200)))        # no variation
    assert np.isnan(wk.pearson(x[:10], x[:10]))         # too few pairs


def test_fit_rpm_recovers_known_relationship():
    rng = np.random.default_rng(0)
    n = 3000
    joined = {"temperature_2m": rng.uniform(20, 40, n), "relative_humidity_2m": rng.uniform(30, 90, n),
              "surface_pressure": rng.uniform(990, 1010, n), "wind_speed_100m": rng.uniform(0, 8, n),
              "q": rng.uniform(30, 40, n), "temp": rng.uniform(120, 150, n)}
    joined["rpm"] = 100 + 2.0 * joined["temperature_2m"] + 5.0 * joined["q"] + rng.normal(0, 0.5, n)
    fit = wk.fit_rpm(joined)
    assert fit["per_unit"]["temperature_2m"] == pytest.approx(2.0, abs=0.05)
    assert fit["per_unit"]["q"] == pytest.approx(5.0, abs=0.05)
    assert fit["r2"] > fit["r2_without_weather"] > 0.3


def test_fit_rpm_drops_saturated_fan_hours():
    rng = np.random.default_rng(1)
    n = 500
    joined = {k: rng.uniform(1, 2, n) for k in ("temperature_2m", "relative_humidity_2m",
                                               "surface_pressure", "wind_speed_100m", "q", "temp")}
    joined["rpm"] = np.full(n, 300.0)
    joined["rpm"][:100] = 449.0
    assert wk.fit_rpm(joined)["hours"] == 400
