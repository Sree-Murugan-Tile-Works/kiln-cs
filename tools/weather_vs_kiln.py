"""Relate the old control system's readings to the hourly weather at the kiln.

Dev-machine tool only. Reads the LabVIEW logs (``tools.kiln_logs``), keeps rows that
``tools.clean_logs`` calls running, averages them to hours and joins ``data/weather.db``.

Frequency: the weather is **hourly** (ERA5 reanalysis, a model fitted to observations, not a
station at the kiln); the logs are one row per minute. The logs are averaged to the hour, so
nothing faster than an hour (a gust, a passing cloud) can show up here.

Usage (project root, virtualenv active)::

    python -m tools.weather_vs_kiln                 # prints the report, writes the figure
    python -m tools.weather_vs_kiln --no-figure
    python -m tools.weather_vs_kiln --start 2021-07-02 --end 2026-11-01

Method
------
Both sets are in IST, so hours join directly. Only July 2021 onward is used by default: the
logged flow changed scale on 2021-07-01 (see ``compare_legacy_flow``), so older q is not
comparable. Because both weather and the kiln have strong seasons, three correlations are
reported for each pair: raw, after removing each calendar month's mean (removes the season),
and after removing each day's mean (keeps only the change through the day).

The flow ``q`` is held at a set point by the PID, so it should not follow the weather; the fan
speed ``rpm`` is what the controller moves to absorb it. ``fit_rpm`` fits that directly.
"""

from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

import numpy as np

from tools import clean_logs, kiln_logs

ROOT = Path(__file__).resolve().parent.parent
WEATHER_DB = ROOT / "data" / "weather.db"
FIGURE_PATH = ROOT / "project" / "weather-vs-kiln.png"

WEATHER_COLUMNS = ("temperature_2m", "relative_humidity_2m", "dew_point_2m", "surface_pressure",
                   "wind_speed_10m", "wind_speed_100m", "wind_gusts_10m", "cloud_cover",
                   "precipitation", "shortwave_radiation")
KILN_COLUMNS = ("temp", "p1", "p2", "dp", "q", "rpm")

DEFAULT_START = "2021-07-02"      # first full day after the flow-scale change
FAN_SATURATED_RPM = 440.0         # the drive tops out at 450; above this the PID has no room


def hourly_aggregate(data: dict, mask: np.ndarray, min_rows: int = 45) -> dict:
    """Average the masked minute rows into hours.

    Keeps an hour only if it has at least ``min_rows`` masked rows (default 45 of 60), so an
    hour that was mostly stopped does not pass on two stray minutes. Adds ``dp = p1 - p2``.
    Returns ``{"hour": datetime64[h], "rows": counts, <column>: means...}``.
    """
    hours = data["time"].astype("datetime64[h]")[mask]
    unique, inverse = np.unique(hours, return_inverse=True)
    counts = np.bincount(inverse)
    keep = counts >= min_rows
    out = {"hour": unique[keep], "rows": counts[keep]}
    for name in ("temp", "q", "rpm", "p1", "p2"):
        sums = np.bincount(inverse, weights=data[name][mask], minlength=len(unique))
        out[name] = (sums / np.maximum(counts, 1))[keep]
    out["dp"] = out["p1"] - out["p2"]
    return out


def load_weather(db_path: Path = WEATHER_DB, model: str = "era5") -> dict:
    """Hourly weather columns for one model as ``{"hour": datetime64[h], <column>: floats}``.

    SQL NULL becomes NaN. Raises FileNotFoundError if the database does not exist (the
    sqlite3 module would otherwise silently create an empty one).
    """
    if not Path(db_path).exists():
        raise FileNotFoundError(f"weather database not found: {db_path} (run tools/fetch_weather.py)")
    with sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True) as conn:
        rows = conn.execute(
            f"SELECT timestamp, {', '.join(WEATHER_COLUMNS)} FROM weather_hourly "
            "WHERE model = ? ORDER BY timestamp", (model,)).fetchall()
    out = {"hour": np.array([r[0] for r in rows], dtype="datetime64[h]")}
    for index, name in enumerate(WEATHER_COLUMNS, start=1):
        out[name] = np.array([np.nan if r[index] is None else r[index] for r in rows], dtype=float)
    return out


def join_hours(kiln: dict, weather: dict) -> dict:
    """Keep the kiln hours that have weather, adding the weather columns to the kiln dict."""
    position = np.searchsorted(weather["hour"], kiln["hour"])
    clipped = np.minimum(position, len(weather["hour"]) - 1)
    found = (position < len(weather["hour"])) & (weather["hour"][clipped] == kiln["hour"])
    out = {key: value[found] for key, value in kiln.items()}
    for name in WEATHER_COLUMNS:
        out[name] = weather[name][clipped[found]]
    return out


def demean_by(values: np.ndarray, groups: np.ndarray) -> np.ndarray:
    """``values`` minus the mean of its group (NaN ignored in the mean)."""
    out = np.asarray(values, dtype=float).copy()
    for group in np.unique(groups):
        sel = groups == group
        out[sel] -= np.nanmean(values[sel])
    return out


def pearson(x: np.ndarray, y: np.ndarray, min_pairs: int = 100) -> float:
    """Pearson correlation over pairs where both are finite; NaN if too few or no variation."""
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < min_pairs or np.std(x[ok]) == 0 or np.std(y[ok]) == 0:
        return float("nan")
    return float(np.corrcoef(x[ok], y[ok])[0, 1])


def correlations(joined: dict) -> dict:
    """``{(weather, kiln): (raw, within_month, within_day)}`` correlations."""
    months = joined["hour"].astype("datetime64[M]")
    days = joined["hour"].astype("datetime64[D]")
    result = {}
    for w in WEATHER_COLUMNS:
        for k in KILN_COLUMNS:
            x, y = joined[w], joined[k]
            ok = np.isfinite(x) & np.isfinite(y)
            if ok.sum() < 100:
                result[(w, k)] = (float("nan"),) * 3
                continue
            result[(w, k)] = (
                pearson(x[ok], y[ok]),
                pearson(demean_by(x[ok], months[ok]), demean_by(y[ok], months[ok])),
                pearson(demean_by(x[ok], days[ok]), demean_by(y[ok], days[ok])))
    return result


def profile(joined: dict, key: np.ndarray, columns: tuple[str, ...]) -> dict:
    """Mean of each column grouped by ``key``: ``{"key": sorted keys, column: means}``."""
    keys = np.unique(key)
    out = {"key": keys}
    for column in columns:
        out[column] = np.array([np.nanmean(joined[column][key == k]) for k in keys])
    return out


def fit_rpm(joined: dict) -> dict:
    """Least-squares fit of fan speed on weather and the operating point.

    Regressors: ambient temperature, relative humidity, surface pressure, 100 m wind speed,
    plus the flow q and duct temperature (what the fan is being asked to do). Hours with the
    fan near its limit are dropped, because there the rpm no longer reflects what was needed.
    Returns coefficients per unit, the effect of one standard deviation (so the regressors can
    be compared), and R squared. ``r2_without_weather`` is the same fit with only q and duct
    temperature, to show what the weather adds.
    """
    names = ["temperature_2m", "relative_humidity_2m", "surface_pressure", "wind_speed_100m",
             "q", "temp"]
    columns = [joined[n] for n in names] + [joined["rpm"]]
    ok = np.all([np.isfinite(c) for c in columns], axis=0) & (joined["rpm"] < FAN_SATURATED_RPM)
    x = np.column_stack([joined[n][ok] for n in names])
    y = joined["rpm"][ok]

    def solve(matrix):
        design = np.column_stack([np.ones(len(matrix)), matrix])
        coef, *_ = np.linalg.lstsq(design, y, rcond=None)
        residual = y - design @ coef
        variance = y.var()
        return coef, (1 - residual.var() / variance) if variance > 0 else float("nan")

    coef, r2 = solve(x)
    _, r2_base = solve(x[:, 4:])
    spread = x.std(axis=0)
    return {"hours": int(ok.sum()), "r2": float(r2), "r2_without_weather": float(r2_base),
            "intercept": float(coef[0]),
            "per_unit": dict(zip(names, (float(c) for c in coef[1:]))),
            "per_std": dict(zip(names, (float(c * s) for c, s in zip(coef[1:], spread))))}


def print_report(joined: dict, corr: dict, fit: dict) -> None:
    print(f"{len(joined['hour'])} joined hours, {joined['hour'][0]} .. {joined['hour'][-1]}")
    print("\nCorrelation  raw / within-month / within-day")
    print(f"{'weather':<22}" + "".join(f"{k:>22}" for k in KILN_COLUMNS))
    for w in WEATHER_COLUMNS:
        cells = "".join("{:>22}".format("%5.2f %5.2f %5.2f" % corr[(w, k)]) for k in KILN_COLUMNS)
        print(f"{w:<22}{cells}")

    print(f"\nFan speed model: {fit['hours']} hours, R2 = {fit['r2']:.3f} "
          f"(q and duct temp alone: {fit['r2_without_weather']:.3f})")
    print(f"  {'regressor':<22} {'rpm per unit':>14} {'rpm per 1 std':>14}")
    for name in fit["per_unit"]:
        print(f"  {name:<22} {fit['per_unit'][name]:>14.3f} {fit['per_std'][name]:>14.2f}")

    hod =(joined["hour"] - joined["hour"].astype("datetime64[D]")).astype(int)
    diurnal = profile(joined, hod, ("temperature_2m", "rpm", "q", "p1", "p2", "dp", "temp"))
    print("\nBy hour of day (IST)    ambient   rpm      q     p1     p2     dp  duct_T")
    for i, h in enumerate(diurnal["key"]):
        print(f"  {int(h):02d}:00            {diurnal['temperature_2m'][i]:7.1f} {diurnal['rpm'][i]:6.1f} "
              f"{diurnal['q'][i]:6.1f} {diurnal['p1'][i]:6.1f} {diurnal['p2'][i]:6.1f} "
              f"{diurnal['dp'][i]:6.1f} {diurnal['temp'][i]:7.1f}")


def make_figure(joined: dict, fit: dict, path: Path = FIGURE_PATH) -> None:
    """Four panels: diurnal profile, monthly profile, rpm against ambient temperature, wind."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    hod = (joined["hour"] - joined["hour"].astype("datetime64[D]")).astype(int)
    month = joined["hour"].astype("datetime64[M]").astype(int) % 12 + 1
    diurnal = profile(joined, hod, ("temperature_2m", "rpm", "p1", "p2"))
    monthly = profile(joined, month, ("temperature_2m", "rpm", "q", "p1", "p2"))

    fig, axes = plt.subplots(2, 2, figsize=(13, 8.5))
    ax = axes[0, 0]
    ax.plot(diurnal["key"], diurnal["rpm"], color="#2a6fbb", label="fan rpm")
    ax.set_xlabel("hour of day (IST)"); ax.set_ylabel("fan rpm", color="#2a6fbb")
    twin = ax.twinx()
    twin.plot(diurnal["key"], diurnal["temperature_2m"], color="#d9692b", label="ambient")
    twin.set_ylabel("ambient temperature (°C)", color="#d9692b")
    ax.set_title("Through the day: fan works hardest when it is warmest")

    ax = axes[0, 1]
    ax.plot(monthly["key"], monthly["rpm"], color="#2a6fbb")
    ax.set_xlabel("month"); ax.set_ylabel("fan rpm", color="#2a6fbb")
    twin = ax.twinx()
    twin.plot(monthly["key"], monthly["temperature_2m"], color="#d9692b")
    twin.set_ylabel("ambient temperature (°C)", color="#d9692b")
    ax.set_title("Through the year")

    ax = axes[1, 0]
    ok = np.isfinite(joined["rpm"]) & np.isfinite(joined["temperature_2m"]) & \
         (joined["rpm"] < FAN_SATURATED_RPM)
    hb = ax.hexbin(joined["temperature_2m"][ok], joined["rpm"][ok], gridsize=45, mincnt=1,
                   cmap="Blues", bins="log")
    fig.colorbar(hb, ax=ax, label="hours (log)")
    ax.set_xlabel("ambient temperature (°C)"); ax.set_ylabel("fan rpm")
    ax.set_title("Fan rpm against ambient temperature (each hour)")

    ax = axes[1, 1]
    ax.scatter(joined["wind_speed_100m"], joined["p1"], s=2, alpha=0.15, color="#2a6fbb", label="p1")
    ax.scatter(joined["wind_speed_100m"], joined["p2"], s=2, alpha=0.15, color="#d9692b", label="p2")
    ax.set_xlabel("wind speed at 100 m (m/s)"); ax.set_ylabel("logged pressure (Pa)")
    ax.legend(markerscale=6)
    ax.set_title("p1 and p2 both rise with wind; their difference does not")

    fig.suptitle(f"Old control system vs hourly weather (R2 of fan-speed model: {fit['r2']:.2f})")
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=110)
    plt.close(fig)


def build_joined(start: str, end: str | None) -> dict:
    data = kiln_logs.load_labview()
    flags = clean_logs.flag_labview(data)
    in_range = data["time"] >= np.datetime64(start)
    if end:
        in_range &= data["time"] < np.datetime64(end)
    kiln = hourly_aggregate(data, flags["running"] & in_range)
    return join_hours(kiln, load_weather())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--start", default=DEFAULT_START)
    parser.add_argument("--end", default=None, help="exclusive end date, default: all data")
    parser.add_argument("--no-figure", action="store_true")
    args = parser.parse_args()

    joined = build_joined(args.start, args.end)
    corr = correlations(joined)
    fit = fit_rpm(joined)
    print_report(joined, corr, fit)
    if not args.no_figure:
        make_figure(joined, fit)
        print(f"\nFigure written to {FIGURE_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
