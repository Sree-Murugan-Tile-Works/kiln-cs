"""Loaders for the legacy kiln control-system logs (LabVIEW flow logs and DAQFactory ASCII logs).

Dev-machine tool only: never deployed to the Pi. Uses numpy and the standard library.

Two data sets live under ``data/kiln_fan_cs/`` (git-ignored, unzipped from ``kiln_fan_cs.zip``):

* ``Labview-Logs/Labview-Logs/DD-MM-YYYY.txt`` - the flue-flow system. One file per day, tab
  separated, one row per minute, no header: ``HH:MM  temp  q  rpm  p1  p2``.
* ``ASCII/ASCII/KilnDA_YYMMDD_HHMMSS.csv`` - DAQFactory logs of the 60 firebox temperature
  points ``P01``..``P60`` plus ``ExhaustTemp_Fan``, one row per 60 s, Unix-time stamps.
  Each CSV has a ``.csv.head`` metadata sibling, which is not read here.

All times are returned as ``datetime64[s]`` in the plant's local clock (IST). The LabVIEW
files carry local clock time. The DAQFactory Unix stamps are **also local clock time stored
as if it were UTC**: read as plain clock time, the PC outages in the ASCII logs line up to
the minute with those in the LabVIEW logs (2021-06-22 10:46 -> 13:25, 2022-07-10 09:46 ->
12:29, 2025-09-16 14:56 -> 17:55, 2025-10-02 11:27 -> 19:29), and they do not line up if 5 h
30 min are added. So no timezone conversion is applied. (The file names, e.g.
``KilnDA_230223_035536``, are the same clock.)

Parsing 3 million rows takes a while, so ``load_labview`` and ``load_ascii`` keep a ``.npz``
cache next to the data. Delete it to force a re-parse.
"""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np

DATA_ROOT = Path(__file__).resolve().parent.parent / "data" / "kiln_fan_cs"
LABVIEW_DIR = DATA_ROOT / "Labview-Logs" / "Labview-Logs"
ASCII_DIR = DATA_ROOT / "ASCII" / "ASCII"
CACHE_DIR = DATA_ROOT / "cache"

LABVIEW_COLUMNS = ("temp", "q", "rpm", "p1", "p2")
ASCII_POINTS = tuple(f"P{i:02d}" for i in range(1, 61)) + ("ExhaustTemp_Fan",)

_LABVIEW_NAME = re.compile(r"^(\d{2})-(\d{2})-(\d{4})\.txt$")


def parse_labview_file(path: Path) -> tuple[np.ndarray, np.ndarray, int]:
    """Parse one daily LabVIEW file.

    Returns ``(times, values, bad_rows)``. ``times`` is ``datetime64[s]``, ``values`` is
    float with one column per ``LABVIEW_COLUMNS`` entry. Rows that do not have exactly six
    tab-separated numeric fields (and a valid ``HH:MM``) are skipped and counted in
    ``bad_rows`` rather than raising, so one corrupt line does not lose a day.
    """
    match = _LABVIEW_NAME.match(path.name)
    if not match:
        raise ValueError(f"not a LabVIEW daily file name (DD-MM-YYYY.txt): {path.name}")
    day, month, year = (int(g) for g in match.groups())
    midnight = np.datetime64(f"{year:04d}-{month:02d}-{day:02d}", "s")  # ValueError if invalid

    times: list[np.datetime64] = []
    rows: list[list[float]] = []
    bad = 0
    with open(path, "r", encoding="ascii", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            fields = line.split("\t")
            try:
                if len(fields) != 1 + len(LABVIEW_COLUMNS):
                    raise ValueError("wrong field count")
                hours, minutes = fields[0].split(":")
                if not (0 <= int(hours) < 24 and 0 <= int(minutes) < 60):
                    raise ValueError("bad clock time")
                values = [float(f) for f in fields[1:]]
            except ValueError:
                bad += 1
                continue
            times.append(midnight + np.timedelta64(int(hours) * 3600 + int(minutes) * 60, "s"))
            rows.append(values)
    return (np.array(times, dtype="datetime64[s]"),
            np.array(rows, dtype=float).reshape(-1, len(LABVIEW_COLUMNS)),
            bad)


def load_labview(directory: Path = LABVIEW_DIR, use_cache: bool = True) -> dict:
    """Load every daily LabVIEW file, sorted by time.

    Returns ``{"time": datetime64[s], "temp": .., "q": .., "rpm": .., "p1": .., "p2": ..,
    "bad_rows": int, "bad_files": [names]}``.
    """
    cache = CACHE_DIR / "labview.npz"
    if use_cache and directory == LABVIEW_DIR and cache.exists():
        with np.load(cache, allow_pickle=False) as npz:
            out = {key: npz[key] for key in ("time", *LABVIEW_COLUMNS)}
            out["bad_rows"] = int(npz["bad_rows"])
            out["bad_files"] = [str(n) for n in npz["bad_files"]]
            return out

    all_times, all_values = [], []
    bad_rows, bad_files = 0, []
    for path in sorted(directory.iterdir()):
        if not _LABVIEW_NAME.match(path.name):
            bad_files.append(path.name)
            continue
        try:
            times, values, bad = parse_labview_file(path)
        except ValueError:
            bad_files.append(path.name)
            continue
        all_times.append(times)
        all_values.append(values)
        bad_rows += bad

    time = np.concatenate(all_times)
    values = np.concatenate(all_values)
    order = np.argsort(time, kind="stable")
    out = {"time": time[order]}
    for index, name in enumerate(LABVIEW_COLUMNS):
        out[name] = values[order, index]
    out["bad_rows"] = bad_rows
    out["bad_files"] = bad_files

    if use_cache and directory == LABVIEW_DIR:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(cache, time=out["time"], bad_rows=bad_rows,
                            bad_files=np.array(bad_files, dtype=str),
                            **{n: out[n] for n in LABVIEW_COLUMNS})
    return out


def _float_or_nan(fields: list[str], index: int | None) -> float:
    """Field ``index`` as a float. A missing column or an empty field (the point was offline
    for that minute) is NaN; any other non-numeric text raises ValueError."""
    if index is None or index >= len(fields) or fields[index].strip() == "":
        return np.nan
    return float(fields[index])


def parse_ascii_file(path: Path) -> tuple[np.ndarray, np.ndarray, int]:
    """Parse one DAQFactory CSV. Returns ``(times, values, bad_rows)``.

    ``values`` has one column per ``ASCII_POINTS`` entry. The header row is used to find the
    columns, so a file with a different column order or a subset of points still loads; points
    it lacks are NaN. Rows with a non-numeric field are skipped and counted.
    """
    with open(path, "r", encoding="ascii", errors="replace") as handle:
        header = handle.readline().strip().split(",")
        if not header or header[0] != "TheTime":
            raise ValueError(f"unexpected header in {path.name}")
        position = {name: i for i, name in enumerate(header)}
        wanted = [position.get(name) for name in ASCII_POINTS]
        times: list[float] = []
        rows: list[list[float]] = []
        bad = 0
        for line in handle:
            line = line.strip()
            if not line:
                continue
            fields = line.split(",")
            try:
                stamp = float(fields[0])
                row = [_float_or_nan(fields, i) for i in wanted]
            except ValueError:
                bad += 1
                continue
            times.append(stamp)
            rows.append(row)
    unix = np.array(times, dtype=float)
    seconds = np.round(unix).astype("int64").astype("datetime64[s]")   # already local clock
    return seconds, np.array(rows, dtype=float).reshape(-1, len(ASCII_POINTS)), bad


def load_ascii(directory: Path = ASCII_DIR, use_cache: bool = True) -> dict:
    """Load every DAQFactory CSV, sorted by time and de-duplicated on the timestamp.

    Returns ``{"time": datetime64[s], "values": (n, 61) array, "points": tuple,
    "bad_rows": int, "bad_files": [names]}``.
    """
    cache = CACHE_DIR / "ascii.npz"
    if use_cache and directory == ASCII_DIR and cache.exists():
        with np.load(cache, allow_pickle=False) as npz:
            return {"time": npz["time"], "values": npz["values"], "points": ASCII_POINTS,
                    "bad_rows": int(npz["bad_rows"]),
                    "bad_files": [str(n) for n in npz["bad_files"]]}

    all_times, all_values = [], []
    bad_rows, bad_files = 0, []
    for path in sorted(directory.glob("KilnDA_*.csv")):
        try:
            times, values, bad = parse_ascii_file(path)
        except (ValueError, OSError):
            bad_files.append(path.name)
            continue
        all_times.append(times)
        all_values.append(values)
        bad_rows += bad

    time = np.concatenate(all_times)
    values = np.concatenate(all_values)
    order = np.argsort(time, kind="stable")
    time, values = time[order], values[order]
    keep = np.concatenate(([True], time[1:] != time[:-1]))   # drop duplicate stamps
    out = {"time": time[keep], "values": values[keep], "points": ASCII_POINTS,
           "bad_rows": bad_rows, "bad_files": bad_files}

    if use_cache and directory == ASCII_DIR:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(cache, time=out["time"], values=out["values"], bad_rows=bad_rows,
                            bad_files=np.array(bad_files, dtype=str))
    return out


def daily_gaps(time: np.ndarray, expected_step_s: int = 60, min_gap_s: int = 300):
    """List the gaps in a sorted time axis: ``[(start, end, minutes)]``.

    A gap is a step larger than ``min_gap_s`` between consecutive samples. ``start`` is the
    last sample before the gap and ``end`` the first after it.
    """
    if len(time) < 2:
        return []
    steps = np.diff(time).astype("timedelta64[s]").astype(int)
    index = np.nonzero(steps > max(min_gap_s, expected_step_s))[0]
    return [(time[i], time[i + 1], int(steps[i] // 60)) for i in index]


if __name__ == "__main__":
    lab = load_labview()
    print(f"LabVIEW: {len(lab['time'])} rows, {lab['time'][0]} .. {lab['time'][-1]}, "
          f"bad rows {lab['bad_rows']}, bad files {len(lab['bad_files'])}")
    asc = load_ascii()
    print(f"ASCII:   {len(asc['time'])} rows, {asc['time'][0]} .. {asc['time'][-1]}, "
          f"bad rows {asc['bad_rows']}, bad files {len(asc['bad_files'])}")
