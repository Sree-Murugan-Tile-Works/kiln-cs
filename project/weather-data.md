# Historical weather data

Hourly past weather for the kiln site, to compare with the old control system's records
(2020 onward, IST). Dev machine only; nothing here runs on the Pi.

## Where it comes from

- **Source:** Open-Meteo historical archive API (`archive-api.open-meteo.com/v1/archive`),
  free, no account or key. The values are **reanalysis**: a weather model fitted to
  observations, not readings from a weather station at the kiln.
- **Requested point:** latitude 8.93 N, longitude 77.38 E (approximate position of
  Pavoorchatram, Tamil Nadu, near the Western Ghats). The exact kiln position is still to
  be confirmed; re-run with `--lat/--lon` if it differs.
- **Grid cells actually returned** (reanalysis is on a grid, so the API snaps the request
  to the nearest cell):

  | Model | Resolution | Cell centre | Elevation reported |
  |---|---|---|---|
  | ERA5 | about 25 km | 9.0 N, 77.5 E | 141 m |
  | ERA5-Land | about 9 km | 8.9 N, 77.4 E | 141 m |

  **Exact kiln position (owner, from Google Maps, 2026-12-05): 8.918431 N, 77.383613 E**
  (registered address: 10/710 Surandai Road, Pavoorchatram 627808; town centre 8.91444 N,
  77.37778 E per Wikipedia). It is about 2 km south-east of the requested point.

  **Decision 2026-12-05: keep the data as downloaded.** The API returned the same two grid
  cells for the requested point, the exact kiln position, the town centre and a point 3 km
  south-west; only the reported elevation changed (141 m, 149 m at the kiln, 155 m at the
  town centre; about 0.1 °C). A one-day test at the kiln position gave the same temperatures
  as the requested point (ERA5 29.1 °C, ERA5-Land 27.4 °C). Re-fetch only if the grid changes.

  Both cells are within about 12 km of the requested point. The terrain next to the ghats
  changes quickly over that distance, so a cell value can differ from the kiln itself.
- **Period:** 2020-01-01 to 2026-11-29 (newest days are published late; re-run to fill).
  Timestamps are IST, ISO-8601, no offset, same style as `kiln_data.timestamp`.

## What is stored

`data/weather.db`, table `weather_hourly(timestamp, model, <12 variables>)`, 60,581 rows
per model (git-ignored). Written by `tools/fetch_weather.py`.

| Variable | Unit | ERA5 | ERA5-Land |
|---|---|---|---|
| `temperature_2m` | °C | yes | yes |
| `relative_humidity_2m` | % | yes | yes |
| `dew_point_2m` | °C | yes | yes |
| `surface_pressure` (at site elevation, not sea level) | hPa | yes | empty |
| `wind_speed_10m` | m/s | yes | empty |
| `wind_speed_100m` | m/s | yes | empty |
| `wind_gusts_10m` | m/s | yes | empty |
| `wind_direction_10m` (direction it blows from) | ° | yes | empty |
| `wind_direction_100m` | ° | yes | empty |
| `cloud_cover` | % | yes | empty |
| `precipitation` | mm | yes | empty |
| `shortwave_radiation` | W/m² | yes | empty |

ERA5 is therefore the only source for pressure, wind, cloud, rain and solar.
Over the common hours ERA5 is on average 2.15 °C warmer than ERA5-Land and 5 points drier,
so the choice of model is not neutral.

Observed ranges (ERA5): temperature 17.2 to 42.5 °C, pressure 985 to 1004 hPa, wind at
10 m 0 to 7.1 m/s (mean 2.2), at 100 m 0 to 10.3 m/s (mean 3.5), gusts up to 20.6 m/s.

## Overview picture

`python tools/plot_weather.py` writes `project/weather-overview.png`: seven time-series
panels (daily mean, with the daily min-max band for temperature; rain is the daily total)
and a bottom row with a wind rose, average wind by month, and by hour of day. Options:
`--start`, `--end`, `--out`, `--db`. It opens the database read-only.

What the picture shows: wind at the site is light (mostly 1 to 4 m/s at 10 m) and comes
mainly from the west to west-south-west, with a smaller north-east share. It is
strongest from May to September and in mid-afternoon, and weakest in April, in
October to November and in the early morning (about 06:00 to 08:00).

## Cautions

- Reanalysis smooths terrain: gusts and local chimney-height wind at the kiln can differ.
  Start logging barometric pressure and wind on the Pi to calibrate against the real site.
- Pressure is at the model's surface elevation (141 m), not the kiln's.

## Comparison with the old control system

Done 2026-12-06: see `kiln-log-data.md` section 4 and `weather-vs-kiln.png`. This data is hourly while the
control logs are per minute, so they are compared at hourly resolution.
