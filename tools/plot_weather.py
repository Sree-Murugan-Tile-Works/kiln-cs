"""Draw one overview picture of everything in data/weather.db.

Dev-machine tool only: it is never deployed to the Pi. Reads the table written by
``tools/fetch_weather.py`` and saves a single PNG.

Usage (from the project root, with the project virtualenv active):

    python tools/plot_weather.py
    python tools/plot_weather.py --start 2024-01-01 --end 2024-12-31 --out project/w2024.png

Layout:

* Seven stacked time-series panels on one shared date axis. The hourly data is reduced
  to one point per day (line = daily mean, shaded band = daily minimum to maximum;
  rain is the daily total): temperature and dew point, humidity, wind speed, pressure,
  cloud cover, solar radiation, rain.
* A bottom row with the wind picture: a wind rose (which way the wind comes FROM, and
  how strong), the average wind by month of the year, and by hour of the day.

ERA5 is blue and ERA5-Land is orange wherever both appear. ERA5-Land only has
temperature, humidity and dew point, so every other panel is ERA5 alone. Colours are
slots 1 to 3 of the dataviz default palette, validated for up to three series.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # headless: write a file, never open a window
import matplotlib.pyplot as plt  # noqa: E402  (must follow the backend choice)
import numpy as np  # noqa: E402

DEFAULT_DB = Path("data") / "weather.db"
DEFAULT_OUT = Path("project") / "weather-overview.png"

# Columns that may be queried. Column names are put into SQL text, so they are checked
# against this list instead of being trusted.
KNOWN_COLUMNS = (
    "temperature_2m",
    "relative_humidity_2m",
    "dew_point_2m",
    "surface_pressure",
    "wind_speed_10m",
    "wind_direction_10m",
    "wind_speed_100m",
    "wind_direction_100m",
    "wind_gusts_10m",
    "cloud_cover",
    "precipitation",
    "shortwave_radiation",
)

# Palette (light surface). Text uses text inks, never series colours.
SURFACE = "#ffffff"
TEXT_PRIMARY = "#191919"
TEXT_SECONDARY = "#666666"
GRID = "#e3e3e3"
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
# Sequential blue, light to dark, for the wind-speed classes of the rose.
ROSE_COLOURS = ("#84b9f3", "#338ced", "#1b64be", "#0e3d7e")

# Wind rose speed classes in m/s: [0,2) [2,4) [4,6) 6 and above.
ROSE_EDGES_MS = (2.0, 4.0, 6.0)
ROSE_LABELS = ("0-2 m/s", "2-4 m/s", "4-6 m/s", "6+ m/s")
ROSE_SECTORS = 16


@dataclass(frozen=True)
class Series:
    """One line on a time-series panel."""

    label: str
    model: str
    column: str
    colour: str
    band: bool = False   # also draw the daily min-max band
    total: bool = False  # daily sum instead of daily mean (rain)


@dataclass(frozen=True)
class Panel:
    title: str
    unit: str
    series: tuple[Series, ...]


PANELS = (
    Panel("Temperature and dew point", "°C", (
        Series("ERA5 temperature", "era5", "temperature_2m", BLUE, band=True),
        Series("ERA5-Land temperature", "era5_land", "temperature_2m", ORANGE),
        Series("ERA5 dew point", "era5", "dew_point_2m", AQUA),
    )),
    Panel("Relative humidity", "%", (
        Series("ERA5", "era5", "relative_humidity_2m", BLUE),
        Series("ERA5-Land", "era5_land", "relative_humidity_2m", ORANGE),
    )),
    Panel("Wind speed", "m/s", (
        Series("10 m", "era5", "wind_speed_10m", BLUE),
        Series("100 m", "era5", "wind_speed_100m", ORANGE),
        Series("Gusts at 10 m", "era5", "wind_gusts_10m", AQUA),
    )),
    Panel("Surface pressure (ERA5)", "hPa", (
        Series("Surface pressure", "era5", "surface_pressure", BLUE),
    )),
    Panel("Cloud cover (ERA5)", "%", (
        Series("Cloud cover", "era5", "cloud_cover", BLUE),
    )),
    Panel("Solar radiation, shortwave (ERA5)", "W/m²", (
        Series("Shortwave radiation", "era5", "shortwave_radiation", BLUE),
    )),
    Panel("Rain, daily total (ERA5)", "mm", (
        Series("Precipitation", "era5", "precipitation", BLUE, total=True),
    )),
)


# ------------------------------------------------------------------ data access


def _check_column(column: str) -> None:
    if column not in KNOWN_COLUMNS:
        raise ValueError(f"unknown weather column {column!r}")


def _bounds(start: date | None, end: date | None) -> tuple[str, str]:
    """Timestamp text bounds [from, to) for the optional inclusive date range."""
    low = f"{start.isoformat()}T00:00" if start else "0000"
    high = f"{(end + timedelta(days=1)).isoformat()}T00:00" if end else "9999"
    return low, high


def query_daily(
    conn: sqlite3.Connection,
    model: str,
    column: str,
    start: date | None = None,
    end: date | None = None,
    total: bool = False,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return (days, value, low, high) with one entry per day that has data.

    value is the daily mean, or the daily sum when ``total`` is set; low and high are
    the daily minimum and maximum (equal to value for a sum).
    """
    _check_column(column)
    low, high = _bounds(start, end)
    if total:
        select = f"SUM({column}), SUM({column}), SUM({column})"
    else:
        select = f"AVG({column}), MIN({column}), MAX({column})"
    rows = conn.execute(
        f"SELECT substr(timestamp, 1, 10) AS day, {select} FROM weather_hourly "
        f"WHERE model = ? AND timestamp >= ? AND timestamp < ? AND {column} IS NOT NULL "
        "GROUP BY day ORDER BY day",
        (model, low, high),
    ).fetchall()
    days = np.array([row[0] for row in rows], dtype="datetime64[D]")
    values = np.array([row[1:] for row in rows], dtype=float).reshape(-1, 3)
    return days, values[:, 0], values[:, 1], values[:, 2]


def query_cycle(
    conn: sqlite3.Connection,
    model: str,
    column: str,
    part: str,
    start: date | None = None,
    end: date | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Mean of a column by month of year (part='month') or hour of day (part='hour')."""
    _check_column(column)
    slices = {"month": "substr(timestamp, 6, 2)", "hour": "substr(timestamp, 12, 2)"}
    if part not in slices:
        raise ValueError(f"part must be one of {tuple(slices)}, got {part!r}")
    low, high = _bounds(start, end)
    rows = conn.execute(
        f"SELECT {slices[part]} AS k, AVG({column}) FROM weather_hourly "
        f"WHERE model = ? AND timestamp >= ? AND timestamp < ? AND {column} IS NOT NULL "
        "GROUP BY k ORDER BY k",
        (model, low, high),
    ).fetchall()
    return np.array([int(row[0]) for row in rows]), np.array([row[1] for row in rows])


def query_wind(
    conn: sqlite3.Connection, start: date | None = None, end: date | None = None
) -> tuple[np.ndarray, np.ndarray]:
    """Hourly ERA5 10 m wind speed (m/s) and direction (degrees it blows FROM)."""
    low, high = _bounds(start, end)
    rows = conn.execute(
        "SELECT wind_speed_10m, wind_direction_10m FROM weather_hourly "
        "WHERE model = 'era5' AND timestamp >= ? AND timestamp < ? "
        "AND wind_speed_10m IS NOT NULL AND wind_direction_10m IS NOT NULL",
        (low, high),
    ).fetchall()
    data = np.array(rows, dtype=float).reshape(-1, 2)
    return data[:, 0], data[:, 1]


def wind_rose_table(
    speeds: np.ndarray, directions: np.ndarray, n_sectors: int = ROSE_SECTORS
) -> np.ndarray:
    """Percent of hours per (speed class, direction sector); the whole table sums to 100.

    Sector 0 is centred on north, so 355 and 5 degrees fall in the same sector.
    """
    if len(speeds) == 0:
        raise ValueError("no wind data in the selected range")
    width = 360.0 / n_sectors
    sector = (((directions + width / 2) % 360) // width).astype(int)
    speed_class = np.digitize(speeds, ROSE_EDGES_MS)
    table = np.zeros((len(ROSE_EDGES_MS) + 1, n_sectors))
    np.add.at(table, (speed_class, sector), 1)
    return table * 100.0 / table.sum()


# --------------------------------------------------------------------- drawing


def _style(ax: plt.Axes) -> None:
    """Recessive axes: no top/right frame, light grid, secondary-ink ticks."""
    ax.set_facecolor(SURFACE)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(colors=TEXT_SECONDARY, labelsize=9, length=3)


def _draw_panel(ax: plt.Axes, conn: sqlite3.Connection, panel: Panel, start, end) -> None:
    for series in panel.series:
        days, value, low, high = query_daily(
            conn, series.model, series.column, start, end, series.total
        )
        if len(days) == 0:
            continue
        if series.total:
            ax.bar(days, value, width=1.0, color=series.colour, label=series.label)
        else:
            if series.band:
                ax.fill_between(days, low, high, color=series.colour, alpha=0.15, linewidth=0)
            ax.plot(days, value, color=series.colour, linewidth=1.0, label=series.label)
    ax.set_title(panel.title, loc="left", fontsize=11, color=TEXT_PRIMARY)
    ax.set_ylabel(panel.unit, color=TEXT_SECONDARY, fontsize=9)
    if len(panel.series) >= 2:
        # Above the plot area, level with the title, so it never covers the lines.
        ax.legend(loc="lower right", bbox_to_anchor=(1.0, 1.0), ncol=len(panel.series),
                  frameon=False, fontsize=9, labelcolor=TEXT_PRIMARY)
    _style(ax)


def _draw_rose(ax: plt.Axes, conn: sqlite3.Connection, start, end) -> None:
    speeds, directions = query_wind(conn, start, end)
    table = wind_rose_table(speeds, directions)
    centres = np.deg2rad(np.arange(ROSE_SECTORS) * 360.0 / ROSE_SECTORS)
    width = 2 * np.pi / ROSE_SECTORS * 0.9
    bottom = np.zeros(ROSE_SECTORS)
    for row, label, colour in zip(table, ROSE_LABELS, ROSE_COLOURS):
        ax.bar(centres, row, width=width, bottom=bottom, color=colour, label=label,
               edgecolor=SURFACE, linewidth=0.8)
        bottom += row
    ax.set_theta_zero_location("N")
    ax.set_theta_direction(-1)  # compass: clockwise
    ax.set_facecolor(SURFACE)
    ax.grid(color=GRID, linewidth=0.8)
    ax.spines["polar"].set_visible(False)
    ax.tick_params(colors=TEXT_SECONDARY, labelsize=8)
    ax.set_title("Wind rose at 10 m: % of hours, direction the wind comes FROM",
                 fontsize=10, color=TEXT_PRIMARY, pad=14)
    ax.legend(loc="lower left", bbox_to_anchor=(-0.2, -0.22), ncol=2, frameon=False,
              fontsize=8, labelcolor=TEXT_PRIMARY)


def _draw_cycle(ax: plt.Axes, conn: sqlite3.Connection, part: str, title: str, start, end) -> None:
    for label, column, colour in (
        ("10 m", "wind_speed_10m", BLUE),
        ("100 m", "wind_speed_100m", ORANGE),
    ):
        keys, means = query_cycle(conn, "era5", column, part, start, end)
        ax.plot(keys, means, color=colour, linewidth=1.5, marker="o", markersize=4,
                markeredgecolor=SURFACE, label=label)
    # Extra pad leaves a line between the title and the legend that sits above the plot.
    ax.set_title(title, loc="left", fontsize=10, color=TEXT_PRIMARY, pad=24)
    ax.set_ylabel("m/s", color=TEXT_SECONDARY, fontsize=9)
    ax.set_ylim(bottom=0)
    ax.legend(loc="lower right", bbox_to_anchor=(1.0, 1.0), ncol=2, frameon=False,
              fontsize=9, labelcolor=TEXT_PRIMARY)
    _style(ax)


def plot_overview(
    conn: sqlite3.Connection, out: Path, start: date | None = None, end: date | None = None
) -> Path:
    """Draw the whole overview and save it to ``out``."""
    total_rows = conn.execute("SELECT COUNT(*) FROM weather_hourly").fetchone()[0]
    if total_rows == 0:
        raise ValueError("weather_hourly is empty; run tools/fetch_weather.py first")

    fig = plt.figure(figsize=(14, 25), facecolor=SURFACE)
    ratios = [1.0] * len(PANELS) + [2.4]
    grid = fig.add_gridspec(len(PANELS) + 1, 3, height_ratios=ratios, hspace=0.55, wspace=0.3)

    first_axis = None
    for index, panel in enumerate(PANELS):
        ax = fig.add_subplot(grid[index, :], sharex=first_axis)
        first_axis = first_axis or ax
        _draw_panel(ax, conn, panel, start, end)

    _draw_rose(fig.add_subplot(grid[-1, 0], projection="polar"), conn, start, end)
    month_axis = fig.add_subplot(grid[-1, 1])
    _draw_cycle(month_axis, conn, "month", "Average wind by month of year", start, end)
    month_axis.set_xticks(range(1, 13), list("JFMAMJJASOND"))
    hour_axis = fig.add_subplot(grid[-1, 2])
    _draw_cycle(hour_axis, conn, "hour", "Average wind by hour of day (IST)", start, end)
    hour_axis.set_xticks(range(0, 24, 3))

    low, high = conn.execute(
        "SELECT MIN(timestamp), MAX(timestamp) FROM weather_hourly WHERE timestamp >= ? "
        "AND timestamp < ?", _bounds(start, end)
    ).fetchone()
    fig.suptitle(
        f"Weather overview, {low[:10]} to {high[:10]} (Open-Meteo reanalysis, IST)",
        fontsize=15, color=TEXT_PRIMARY, y=0.905, x=0.125, ha="left",
    )
    fig.text(0.125, 0.892, "Lines: daily mean. Shaded band: daily minimum to maximum. "
             "ERA5-Land has only temperature, humidity and dew point.",
             fontsize=9, color=TEXT_SECONDARY, ha="left")

    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=130, facecolor=SURFACE, bbox_inches="tight")
    plt.close(fig)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--start", type=date.fromisoformat, default=None)
    parser.add_argument("--end", type=date.fromisoformat, default=None)
    args = parser.parse_args(argv)

    if not args.db.exists():
        print(f"{args.db} not found; run tools/fetch_weather.py first", file=sys.stderr)
        return 1
    # Read-only: this tool must never change the weather data.
    with sqlite3.connect(f"file:{args.db.as_posix()}?mode=ro", uri=True) as conn:
        out = plot_overview(conn, args.out, args.start, args.end)
    print(f"Saved {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
