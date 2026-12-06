"""Compare the logged flow (q) with candidate flow formulas, to pin down the legacy formula.

Dev-machine tool only. Reads the LabVIEW logs, keeps the rows ``clean_logs`` calls running,
and for each candidate formula reports how well ``q_logged / q_formula`` stays constant:

    median ratio   the scale factor between the log and the formula (1.0 = exact match)
    rms log error  spread of the ratio around its median, as a fraction (0.002 = 0.2 %)

A formula that is right has a small spread. The scale factor may differ, which would only mean
a constant (units, area) is wrong.

Usage (project root, virtualenv active)::

    python -m tools.compare_legacy_flow

Candidates
----------
    legacy        ``legacy_flow``: gauge pressure + 101325 Pa, *1000 outside the square root
    no_atmos      the same, without adding atmosphere (ratio of gauge pressures)
    repo_calc_pv  ``fan-ctrl/calculation.calc_pv`` with the ``config.py`` default constants,
                  gauge pressures and deg C (what the daemon computes). Before 2026-12-06 this
                  scored 2.2 times off with 6 % scatter; it is now the legacy form and ~1.00

The logged flow changed scale on one day (found automatically from the daily median of
``q / legacy``); each side of the change is scored separately.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np

from tools import clean_logs, kiln_logs
from tools.legacy_flow import legacy_flow

FAN_CTRL_DIR = Path(__file__).resolve().parent.parent / "fan-ctrl"

# config.py parameters_definition defaults for the orifice constants.
REPO_DEFAULT_CONSTANTS = {"c": 0.7, "a2": 0.6096 ** 2, "z": 0.981213836, "r": 8.31445,
                          "m": 89, "k": 1.4}


def repo_calc_pv_series(temp_c, p1, p2, constants: dict | None = None) -> np.ndarray:
    """``calculation.calc_pv`` applied row by row; NaN where it raises (it does on bad input).

    ``calc_pv`` takes gauge pressures in Pa and temperature in deg C (it adds the atmosphere
    and 273 itself), which is how the logs store them.
    """
    if str(FAN_CTRL_DIR) not in sys.path:
        sys.path.insert(0, str(FAN_CTRL_DIR))
    from calculation import calc_pv          # noqa: E402  (needs fan-ctrl on the path)
    from utils import AttrDict               # noqa: E402

    cfg = AttrDict({**REPO_DEFAULT_CONSTANTS, **(constants or {})})
    out = np.full(len(temp_c), np.nan)
    for i, (t, a, b) in enumerate(zip(temp_c, p1, p2)):
        try:
            out[i] = calc_pv(cfg, AttrDict({"t": float(t), "p1": float(a), "p2": float(b)}))
        except (ValueError, ZeroDivisionError, OverflowError):
            pass
    return out


def find_scale_changes(time: np.ndarray, ratio: np.ndarray, factor: float = 3.0,
                       min_rows_per_day: int = 60) -> list[np.datetime64]:
    """Days on which the daily median of ``ratio`` jumps by more than ``factor`` (either way).

    ``ratio`` is ``q_logged / q_formula`` (NaN rows ignored). Days with fewer than
    ``min_rows_per_day`` usable rows are skipped. Returns the first day of each new level.
    """
    days = time.astype("datetime64[D]")
    ok = np.isfinite(ratio) & (ratio > 0)
    medians, day_list = [], []
    for day in np.unique(days[ok]):
        sel = ok & (days == day)
        if sel.sum() >= min_rows_per_day:
            medians.append(np.median(ratio[sel]))
            day_list.append(day)
    changes = []
    for index in range(1, len(medians)):
        jump = medians[index] / medians[index - 1]
        if jump > factor or jump < 1 / factor:
            changes.append(day_list[index])
    return changes


def score(q_logged: np.ndarray, q_formula: np.ndarray) -> dict:
    """Median ratio and rms of the log ratio, over rows where both are positive and finite."""
    ok = np.isfinite(q_logged) & np.isfinite(q_formula) & (q_logged > 0) & (q_formula > 0)
    if ok.sum() < 2:
        return {"rows": int(ok.sum()), "median_ratio": math.nan, "rms_log_error": math.nan}
    log_ratio = np.log(q_logged[ok] / q_formula[ok])
    return {"rows": int(ok.sum()), "median_ratio": float(np.exp(np.median(log_ratio))),
            "rms_log_error": float(np.sqrt(np.mean((log_ratio - np.median(log_ratio)) ** 2)))}


def usable_rows(data: dict) -> np.ndarray:
    """Rows to fit on: running, with a pressure drop (p2 below p1) and flow above noise."""
    flags = clean_logs.flag_labview(data)
    with np.errstate(invalid="ignore"):
        return flags["running"] & (data["p1"] > 20) & (data["p2"] > 0) & \
               (data["p2"] < data["p1"]) & (data["q"] > 0.5)


def main() -> None:
    data = kiln_logs.load_labview()
    rows = usable_rows(data)
    time = data["time"][rows]
    temp, p1, p2, q = (data[c][rows] for c in ("temp", "p1", "p2", "q"))

    legacy = legacy_flow(temp, p1, p2)
    changes = find_scale_changes(time, q / legacy)
    edges = [time[0]] + [np.datetime64(c, "s") for c in changes] + [time[-1] + np.timedelta64(1, "s")]
    print("Scale changes found in q / legacy:", ", ".join(str(c) for c in changes) or "none")

    for start, end in zip(edges[:-1], edges[1:]):
        sel = (time >= start) & (time < end)
        # Skip the day of the change itself: the logged value is part old, part new.
        sel &= time.astype("datetime64[D]") != start.astype("datetime64[D]")
        # Sample the slow row-by-row calc_pv; the other formulas use every row.
        sample = np.nonzero(sel)[0][::20]
        print(f"\n{start.astype('datetime64[D]')} -> {(end - np.timedelta64(1, 's')).astype('datetime64[D]')}"
              f"   ({int(sel.sum())} rows)")
        print(f"  {'candidate':<14} {'rows':>8} {'median ratio':>14} {'rms log error':>14}")
        candidates = {
            "legacy": (sel, legacy[sel], q[sel]),
            "no_atmos": (sel, legacy_flow(temp[sel], p1[sel], p2[sel], atmosphere_pa=0.0), q[sel]),
            "repo_calc_pv": (sample, repo_calc_pv_series(temp[sample], p1[sample], p2[sample]), q[sample]),
        }
        for name, (_, formula, logged) in candidates.items():
            result = score(logged, formula)
            print(f"  {name:<14} {result['rows']:>8} {result['median_ratio']:>14.4f} "
                  f"{100 * result['rms_log_error']:>13.2f}%")


if __name__ == "__main__":
    main()
