"""Tests for tools/plot_weather.py, using a small synthetic database (no network)."""

from __future__ import annotations

import importlib.util
import sqlite3
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pytest

_SPEC = importlib.util.spec_from_file_location(
    "plot_weather", Path(__file__).resolve().parents[2] / "tools" / "plot_weather.py"
)
pw = importlib.util.module_from_spec(_SPEC)
sys.modules["plot_weather"] = pw  # dataclasses look their module up here
_SPEC.loader.exec_module(pw)


@pytest.fixture()
def conn() -> sqlite3.Connection:
    """Three days of hourly rows: ERA5 with everything, ERA5-Land with temperature only."""
    db = sqlite3.connect(":memory:")
    columns = ", ".join(f"{name} REAL" for name in pw.KNOWN_COLUMNS)
    db.execute(
        f"CREATE TABLE weather_hourly (timestamp TEXT, model TEXT, {columns}, "
        "PRIMARY KEY (timestamp, model))"
    )
    placeholders = ",".join("?" * (2 + len(pw.KNOWN_COLUMNS)))
    for day in (1, 2, 3):
        for hour in range(24):
            stamp = f"2024-03-{day:02d}T{hour:02d}:00"
            era5 = {name: float(index + hour) for index, name in enumerate(pw.KNOWN_COLUMNS)}
            era5["wind_direction_10m"] = 90.0
            db.execute(f"INSERT INTO weather_hourly VALUES ({placeholders})",
                       (stamp, "era5", *era5.values()))
            land = {name: None for name in pw.KNOWN_COLUMNS}
            land["temperature_2m"] = 20.0
            db.execute(f"INSERT INTO weather_hourly VALUES ({placeholders})",
                       (stamp, "era5_land", *land.values()))
    db.commit()
    return db


# ------------------------------------------------------------------- query_daily


def test_daily_mean_min_max(conn):
    days, value, low, high = pw.query_daily(conn, "era5", "temperature_2m")
    assert len(days) == 3
    assert value[0] == pytest.approx(11.5)  # mean of 0..23
    assert low[0] == 0.0 and high[0] == 23.0


def test_daily_total_sums_instead_of_averaging(conn):
    _, value, _, _ = pw.query_daily(conn, "era5", "temperature_2m", total=True)
    assert value[0] == pytest.approx(sum(range(24)))


def test_daily_date_range_is_inclusive(conn):
    days, *_ = pw.query_daily(conn, "era5", "temperature_2m",
                              date(2024, 3, 2), date(2024, 3, 2))
    assert [str(d) for d in days] == ["2024-03-02"]


def test_daily_empty_column_gives_no_days(conn):
    days, value, _, _ = pw.query_daily(conn, "era5_land", "wind_speed_10m")
    assert len(days) == 0 and len(value) == 0


def test_unknown_column_is_rejected(conn):
    with pytest.raises(ValueError, match="unknown weather column"):
        pw.query_daily(conn, "era5", "temperature_2m; DROP TABLE weather_hourly")


# ------------------------------------------------------------------ query_cycle


def test_cycle_by_hour_and_month(conn):
    hours, hour_means = pw.query_cycle(conn, "era5", "temperature_2m", "hour")
    assert list(hours) == list(range(24))
    assert hour_means[5] == 5.0
    months, _ = pw.query_cycle(conn, "era5", "temperature_2m", "month")
    assert list(months) == [3]


def test_cycle_rejects_bad_part(conn):
    with pytest.raises(ValueError, match="part must be"):
        pw.query_cycle(conn, "era5", "temperature_2m", "week")


# --------------------------------------------------------------- wind_rose_table


def test_rose_sums_to_100_percent():
    speeds = np.array([1.0, 3.0, 5.0, 8.0])
    table = pw.wind_rose_table(speeds, np.array([0.0, 90.0, 180.0, 270.0]))
    assert table.sum() == pytest.approx(100.0)
    assert table.shape == (4, 16)


def test_rose_north_wraps_around():
    """355 and 5 degrees are both 'north'; 360 is north too."""
    table = pw.wind_rose_table(np.array([1.0, 1.0, 1.0]), np.array([355.0, 5.0, 360.0]))
    assert table[0, 0] == pytest.approx(100.0)


def test_rose_speed_class_edges():
    """Exactly 2 m/s belongs to the 2-4 class, not 0-2."""
    table = pw.wind_rose_table(np.array([2.0]), np.array([90.0]))
    assert table[1].sum() == pytest.approx(100.0)


def test_rose_empty_input_raises():
    with pytest.raises(ValueError, match="no wind data"):
        pw.wind_rose_table(np.array([]), np.array([]))


# ------------------------------------------------------------------------- plot


def test_overview_writes_png(conn, tmp_path):
    out = pw.plot_overview(conn, tmp_path / "sub" / "overview.png")
    assert out.exists()
    assert out.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_overview_empty_table_raises(tmp_path):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE weather_hourly (timestamp TEXT, model TEXT)")
    with pytest.raises(ValueError, match="empty"):
        pw.plot_overview(db, tmp_path / "x.png")


def test_main_missing_db_returns_error(tmp_path):
    assert pw.main(["--db", str(tmp_path / "none.db"), "--out", str(tmp_path / "o.png")]) == 1
