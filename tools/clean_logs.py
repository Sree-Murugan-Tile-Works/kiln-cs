"""Flag abnormal rows in the LabVIEW flow logs. Nothing is deleted or modified.

Dev-machine tool only. Every check returns a boolean mask over the loaded rows, so analysis
code can choose what to keep. The thresholds are defaults found by looking at the data
(see ``project/kiln-log-data.md``); change them through ``Thresholds``.

Usage (project root, virtualenv active)::

    python -m tools.clean_logs                   # summary per year + long not-running periods
    python -m tools.clean_logs --min-hours 24    # only list stops of a day or more

What the flags mean
-------------------
Sensor / logging faults (the value is not a real reading):
    bad_temp   temperature outside ``temp_range`` (the log has garbage like -2.4e13)
    bad_rpm    rpm outside ``rpm_range`` (the log has -385 as an "off / no signal" value and
               values up to 12 million)
    bad_p1     p1 outside ``p_range``
    bad_p2     p2 outside ``p_range``
    bad_q      q missing (NaN) or outside ``q_range``
    stuck      temp, p1 or p2 repeated an identical value for ``stuck_minutes`` or longer
               while the fan was running. rpm and q are not checked: the PID holds them
               steady for hours (q 49.3 for days in Oct 2026) and that is normal
Operating state:
    fan_off    rpm below ``fan_on_rpm`` (including the -385 value)
    cold       temperature below ``running_min_temp``: the flue is near ambient, the kiln is
               not firing (or has not warmed up yet)
Combined:
    valid      none of the six fault flags above
    running    valid and not fan_off and not cold: the rows to use when studying the system
               under control
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass

import numpy as np

from tools import kiln_logs


@dataclass(frozen=True)
class Thresholds:
    temp_range: tuple[float, float] = (-20.0, 600.0)     # deg C
    rpm_range: tuple[float, float] = (0.0, 1000.0)       # drive max is 450 rpm
    p_range: tuple[float, float] = (-50.0, 400.0)        # Pa, transmitters are 0-250 Pa
    q_range: tuple[float, float] = (0.0, 100.0)
    fan_on_rpm: float = 150.0
    running_min_temp: float = 80.0
    stuck_minutes: int = 120


def _outside(values: np.ndarray, low_high: tuple[float, float]) -> np.ndarray:
    low, high = low_high
    with np.errstate(invalid="ignore"):
        return ~((values >= low) & (values <= high))    # NaN counts as outside


def stuck_mask(values: np.ndarray, min_run: int) -> np.ndarray:
    """True for every sample inside a run of ``min_run`` or more identical values.

    NaN is never "equal", so missing data does not count as stuck.
    """
    values = np.asarray(values, dtype=float)
    mask = np.zeros(len(values), dtype=bool)
    if len(values) < max(min_run, 2):
        return mask
    same = np.concatenate(([False], values[1:] == values[:-1]))   # same as previous sample
    start = None
    for index in range(len(values) + 1):
        if index < len(values) and same[index]:
            if start is None:
                start = index - 1
        else:
            if start is not None and index - start >= min_run:
                mask[start:index] = True
            start = None
    return mask


def flag_labview(data: dict, thresholds: Thresholds = Thresholds()) -> dict[str, np.ndarray]:
    """Return the flag masks described in the module docstring for ``load_labview`` data."""
    t = thresholds
    flags = {
        "bad_temp": _outside(data["temp"], t.temp_range),
        "bad_rpm": _outside(data["rpm"], t.rpm_range),
        "bad_p1": _outside(data["p1"], t.p_range),
        "bad_p2": _outside(data["p2"], t.p_range),
        "bad_q": _outside(data["q"], t.q_range),
    }
    fan_off = ~(data["rpm"] >= t.fan_on_rpm)             # NaN counts as off
    with np.errstate(invalid="ignore"):
        cold = ~(data["temp"] >= t.running_min_temp)
    flags["fan_off"] = fan_off
    flags["cold"] = cold

    stuck = np.zeros(len(data["time"]), dtype=bool)
    for name in ("temp", "p1", "p2"):
        stuck |= stuck_mask(data[name], t.stuck_minutes)
    flags["stuck"] = stuck & ~fan_off                    # a stopped fan legitimately repeats

    faults = ("bad_temp", "bad_rpm", "bad_p1", "bad_p2", "bad_q", "stuck")
    valid = ~np.any([flags[name] for name in faults], axis=0)
    flags["valid"] = valid
    flags["running"] = valid & ~fan_off & ~cold
    return flags


def segments(mask: np.ndarray, time: np.ndarray, min_minutes: int = 60,
             max_join_minutes: int = 10):
    """Contiguous True stretches of ``mask`` as ``[(start, end, minutes)]``.

    Stretches separated by at most ``max_join_minutes`` of False are joined, so one good
    minute inside a long stop does not split it. Stretches shorter than ``min_minutes`` are
    dropped. ``minutes`` is the time span, not the row count, so missing rows still count.
    """
    index = np.nonzero(mask)[0]
    if len(index) == 0:
        return []
    out = []
    first = last = index[0]
    for i in index[1:]:
        gap = (time[i] - time[last]).astype("timedelta64[s]").astype(int) / 60
        if gap > max_join_minutes:
            out.append((first, last))
            first = i
        last = i
    out.append((first, last))
    result = []
    for a, b in out:
        minutes = int((time[b] - time[a]).astype("timedelta64[s]").astype(int) // 60) + 1
        if minutes >= min_minutes:
            result.append((time[a], time[b], minutes))
    return result


def summarise_by_year(data: dict, flags: dict[str, np.ndarray]) -> list[dict]:
    """Per-year row counts and the percentage of rows carrying each flag."""
    years = data["time"].astype("datetime64[Y]").astype(int) + 1970
    rows = []
    for year in np.unique(years):
        sel = years == year
        row = {"year": int(year), "rows": int(sel.sum())}
        for name, mask in flags.items():
            row[name] = 100.0 * float(mask[sel].mean())
        rows.append(row)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--min-hours", type=float, default=6.0,
                        help="list not-running periods at least this long (default 6)")
    args = parser.parse_args()

    data = kiln_logs.load_labview()
    flags = flag_labview(data)
    names = ["bad_temp", "bad_rpm", "bad_p1", "bad_p2", "bad_q", "stuck", "fan_off", "cold",
             "valid", "running"]
    print("Percent of rows carrying each flag, per year")
    print(f"{'year':>5} {'rows':>8} " + " ".join(f"{n:>8}" for n in names))
    for row in summarise_by_year(data, flags):
        print(f"{row['year']:>5} {row['rows']:>8} " + " ".join(f"{row[n]:8.2f}" for n in names))

    print(f"\nNot-running periods of {args.min_hours:g} h or more "
          "(fan off, cold, or sensor fault):")
    stops = segments(~flags["running"], data["time"], int(args.min_hours * 60))
    for start, end, minutes in stops:
        print(f"  {start} -> {end}  {minutes / 60:8.1f} h")
    print(f"  {len(stops)} periods, {sum(m for _, _, m in stops) / 60 / 24:.0f} days in total")

    print("\nGaps in the time axis longer than 5 min:")
    for start, end, minutes in kiln_logs.daily_gaps(data["time"]):
        if minutes >= 60:
            print(f"  {start} -> {end}  {minutes / 60:8.1f} h missing")


if __name__ == "__main__":
    main()
