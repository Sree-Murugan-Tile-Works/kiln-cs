"""Download hourly historical weather from Open-Meteo into a SQLite table.

Dev-machine tool only: it is never deployed to the Pi. No account or API key is needed.

Usage (from the project root, with the project virtualenv active):

    python tools/fetch_weather.py
    python tools/fetch_weather.py --start 2020-01-01 --end 2026-12-05
    python tools/fetch_weather.py --lat 8.93 --lon 77.38 --db data/weather.db

Both reanalysis datasets are fetched so they can be compared:

* ``era5``       - about 25 km grid, 1940 to now, returns every variable below.
* ``era5_land``  - about 9-11 km grid, 1950 to now, finer, but in practice returns only
                   temperature_2m, relative_humidity_2m and dew_point_2m (checked on the
                   downloaded data). Pressure, all wind, cloud, rain and radiation stay
                   NULL for this model, so ERA5 is the only source for them.

Timestamps are requested in ``Asia/Kolkata`` (IST) and stored as ISO-8601 text without
an offset, the same style as ``kiln_data.timestamp``, so the two can be joined directly.
Pressure is ``surface_pressure`` (at site elevation), not sea-level pressure.

Re-running is safe: rows already in the table are kept, and hours the API has no value
for yet (the newest few days) are skipped, so a later run fills them in.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from typing import Callable, Iterator

API_URL = "https://archive-api.open-meteo.com/v1/archive"
TIMEZONE = "Asia/Kolkata"
MODELS = ("era5", "era5_land")

# Approximate position of Pavoorchatram. Override with --lat / --lon once the exact
# kiln position is known.
DEFAULT_LAT = 8.93
DEFAULT_LON = 77.38
DEFAULT_START = date(2020, 1, 1)
DEFAULT_DB = Path("data") / "weather.db"

# Open-Meteo hourly variable name -> column name. Names are identical on purpose so
# the table matches the API documentation.
VARIABLES = (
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

MAX_ATTEMPTS = 5
BACKOFF_SECONDS = 5.0
REQUEST_TIMEOUT_SECONDS = 60
PAUSE_BETWEEN_REQUESTS_SECONDS = 1.0

Fetcher = Callable[[str], dict]


def year_chunks(start: date, end: date) -> Iterator[tuple[date, date]]:
    """Split [start, end] into pieces that never cross a calendar year.

    One request per year keeps each response small and stays inside the API's rate limits.
    """
    if end < start:
        raise ValueError(f"end {end} is before start {start}")
    chunk_start = start
    while chunk_start <= end:
        chunk_end = min(date(chunk_start.year, 12, 31), end)
        yield chunk_start, chunk_end
        chunk_start = chunk_end + timedelta(days=1)


def build_url(lat: float, lon: float, start: date, end: date, model: str) -> str:
    """Build the archive API URL for one model and one date range."""
    if model not in MODELS:
        raise ValueError(f"unknown model {model!r}; expected one of {MODELS}")
    query = {
        "latitude": lat,
        "longitude": lon,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "hourly": ",".join(VARIABLES),
        "models": model,
        "timezone": TIMEZONE,
        "wind_speed_unit": "ms",
    }
    return f"{API_URL}?{urllib.parse.urlencode(query)}"


def fetch_json(url: str) -> dict:
    """GET a URL and decode the JSON body, retrying on rate limits and server errors."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(url, timeout=REQUEST_TIMEOUT_SECONDS) as response:
                return json.load(response)
        except urllib.error.HTTPError as err:
            retryable = err.code == 429 or err.code >= 500
            if not retryable or attempt == MAX_ATTEMPTS:
                # A 400 body carries the API's own reason, which is more useful than the code.
                detail = err.read().decode("utf-8", errors="replace")
                raise RuntimeError(f"Open-Meteo returned HTTP {err.code}: {detail}") from err
        except (urllib.error.URLError, TimeoutError) as err:
            if attempt == MAX_ATTEMPTS:
                raise RuntimeError(f"Could not reach Open-Meteo: {err}") from err
        wait = BACKOFF_SECONDS * attempt
        print(f"  attempt {attempt} failed, retrying in {wait:.0f} s", file=sys.stderr)
        time.sleep(wait)
    raise AssertionError("unreachable")  # the loop always returns or raises


def parse_rows(payload: dict, model: str) -> list[tuple]:
    """Turn an API response into (timestamp, model, *VARIABLES) rows.

    Hours where every variable is null (data not published yet) are dropped.
    A variable the model does not provide is absent or all-null and becomes NULL.
    """
    hourly = payload.get("hourly")
    if not hourly or "time" not in hourly:
        raise ValueError(f"response has no hourly data: {str(payload)[:200]}")
    times = hourly["time"]
    columns = []
    for name in VARIABLES:
        values = hourly.get(name)
        if values is not None and len(values) != len(times):
            raise ValueError(f"{name} has {len(values)} values for {len(times)} hours")
        columns.append(values if values is not None else [None] * len(times))

    rows = []
    for index, timestamp in enumerate(times):
        values = tuple(column[index] for column in columns)
        if all(value is None for value in values):
            continue
        rows.append((timestamp, model, *values))
    return rows


def create_table(conn: sqlite3.Connection) -> None:
    """Create the weather_hourly table if it does not exist."""
    columns = ",\n    ".join(f"{name} REAL" for name in VARIABLES)
    conn.execute(
        f"""CREATE TABLE IF NOT EXISTS weather_hourly (
    timestamp TEXT NOT NULL,   -- ISO-8601, IST, no offset
    model TEXT NOT NULL,       -- 'era5' or 'era5_land'
    {columns},
    PRIMARY KEY (timestamp, model)
)"""
    )


def save_rows(conn: sqlite3.Connection, rows: list[tuple]) -> int:
    """Insert rows, keeping any that already exist. Returns the number newly added."""
    placeholders = ",".join("?" * (2 + len(VARIABLES)))
    before = conn.total_changes
    conn.executemany(f"INSERT OR IGNORE INTO weather_hourly VALUES ({placeholders})", rows)
    conn.commit()
    return conn.total_changes - before


def download(
    conn: sqlite3.Connection,
    lat: float,
    lon: float,
    start: date,
    end: date,
    fetch: Fetcher = fetch_json,
    pause: float = PAUSE_BETWEEN_REQUESTS_SECONDS,
) -> dict[str, int]:
    """Fetch every model for every year chunk and store it. Returns rows added per model."""
    create_table(conn)
    added = {model: 0 for model in MODELS}
    for model in MODELS:
        for chunk_start, chunk_end in year_chunks(start, end):
            print(f"{model}: {chunk_start} to {chunk_end}")
            payload = fetch(build_url(lat, lon, chunk_start, chunk_end, model))
            added[model] += save_rows(conn, parse_rows(payload, model))
            time.sleep(pause)
    return added


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--lat", type=float, default=DEFAULT_LAT)
    parser.add_argument("--lon", type=float, default=DEFAULT_LON)
    parser.add_argument("--start", type=date.fromisoformat, default=DEFAULT_START)
    # The API rejects today and later ("out of allowed range"), so default to yesterday.
    parser.add_argument(
        "--end", type=date.fromisoformat, default=date.today() - timedelta(days=1)
    )
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    args = parser.parse_args(argv)

    args.db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(args.db) as conn:
        added = download(conn, args.lat, args.lon, args.start, args.end)
    for model, count in added.items():
        print(f"{model}: {count} new rows")
    print(f"Saved to {args.db}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
