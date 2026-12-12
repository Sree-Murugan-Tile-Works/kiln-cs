"""Turn the sampled wall pressures of a finished case into the discharge coefficient.

Plan: `project/nozzle-cfd-plan.md`. The solver's pressure is p / rho (m2/s2), so with the tap pressures P1 and P2:

    Q_ideal = A2 * E * sqrt(2 * (P1 - P2))        E = 1 / sqrt(1 - (A2/A1)^2)        C = Q / Q_ideal

(`(A2/A1)^2` is beta^4.) Pressures are the mean of the last `average_last` iterations of the `taps` function object
(`postProcessing/taps/<iteration>/points_p.xy`); their spread over that window is reported so a case that has not settled shows up.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

SAMPLE_DIR = "taps"


def approach_factor(a1_m2: float, a2_m2: float) -> float:
    if a2_m2 >= a1_m2:
        raise ValueError("the throat must be smaller than the inlet")
    return 1.0 / math.sqrt(1.0 - (a2_m2 / a1_m2) ** 2)


def discharge_coefficient(q_m3s: float, a1_m2: float, a2_m2: float, dp_kinematic: float) -> float:
    """C = Q / (A2 * E * sqrt(2 * dP/rho)); needs a positive pressure drop."""
    if dp_kinematic <= 0:
        raise ValueError(f"the pressure drop must be positive, got {dp_kinematic}")
    return q_m3s / (a2_m2 * approach_factor(a1_m2, a2_m2) * math.sqrt(2.0 * dp_kinematic))


def read_samples(case_dir: Path, sample_dir: str = SAMPLE_DIR) -> tuple[np.ndarray, np.ndarray]:
    """(iterations, pressures): pressures has one row per sample time and one column per probe point, in probe order."""
    root = Path(case_dir) / "postProcessing" / sample_dir
    times = sorted((float(d.name), d) for d in root.iterdir() if d.is_dir()) if root.is_dir() else []
    if not times:
        raise FileNotFoundError(f"no samples in {root}")
    rows, kept = [], []
    for time, directory in times:
        files = sorted(directory.glob("*_p.xy")) or sorted(directory.glob("*.xy"))
        if not files:
            continue
        data = np.atleast_2d(np.loadtxt(files[0]))
        rows.append(data[:, -1])
        kept.append(time)
    if not rows:
        raise FileNotFoundError(f"no .xy sample files under {root}")
    counts = {len(r) for r in rows}
    if len(counts) != 1:
        raise ValueError(f"the number of sampled points changed between times: {sorted(counts)}")
    return np.array(kept), np.vstack(rows)


def window_mean(times: np.ndarray, values: np.ndarray, last: float) -> tuple[np.ndarray, np.ndarray]:
    """Mean and standard deviation of each column over the samples within `last` iterations of the final one."""
    mask = times >= times.max() - last
    return values[mask].mean(axis=0), values[mask].std(axis=0)


def analyse_case(case_dir: Path) -> dict:
    """The result for one finished case, from its case.json and samples."""
    case_dir = Path(case_dir)
    meta = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
    setup = meta["setup"]
    q, a1, a2 = setup["q_m3s"], meta["a1_m2"], meta["a2_m2"]
    times, pressures = read_samples(case_dir)
    mean, _ = window_mean(times, pressures, setup["average_last"])
    p1_index, p2_index = meta["tap_index"]["p1"], meta["tap_index"]["p2"]
    dp_tap = mean[p1_index] - mean[p2_index]
    in_window = times >= times.max() - setup["average_last"]
    dp_series = pressures[in_window, p1_index] - pressures[in_window, p2_index]
    result = {"case": case_dir.name, "kind": meta["kind"], "q_m3s": q, "a1_m2": a1, "a2_m2": a2, "beta": math.sqrt(a2 / a1),
              "dp_kinematic": dp_tap, "dp_relative_spread": float(dp_series.std() / abs(dp_tap)) if dp_tap else math.nan,
              "samples_in_window": int(in_window.sum()), "iterations": float(times.max()),
              "c_tap": discharge_coefficient(q, a1, a2, dp_tap),
              "throat_velocity_m_s": q / a2, "throat_reynolds": q / a2 * math.sqrt(4 * a2 / math.pi) / setup["nu"],
              "reynolds_inlet_diameter": 4 * q / (math.pi * math.sqrt(4 * setup["inlet_area_m2"] / math.pi) * setup["nu"])}
    lines = meta.get("wall_lines")
    if lines:
        result["c_vs_p1_position"] = [{"u_mm": u, "c": discharge_coefficient(q, area, a2, mean[i] - mean[p2_index])}
                                      for u, area, i in zip(lines["p1"]["u_mm"], lines["p1"]["area_m2"], lines["p1"]["index"])
                                      if area > a2 and mean[i] > mean[p2_index]]
        result["c_vs_p2_position"] = [{"u_mm": u, "c": discharge_coefficient(q, a1, a2, mean[p1_index] - mean[i])}
                                      for u, i in zip(lines["p2"]["u_mm"], lines["p2"]["index"]) if mean[p1_index] > mean[i]]
    ring = meta.get("ring_index")
    if ring:
        dp_ring = mean[ring["p1"]].mean() - mean[ring["p2"]].mean()
        result["c_ring"] = discharge_coefficient(q, a1, a2, dp_ring)
    return result


def format_table(results: list[dict], reference: float | None = None) -> str:
    lines = [f"{'case':<28}{'Q m3/s':>8}{'Re throat':>11}{'dP/rho':>9}{'spread':>8}{'C tap':>8}{'C ring':>8}" + (f"{'vs ref':>8}" if reference else "")]
    for r in results:
        ring = f"{r['c_ring']:8.4f}" if "c_ring" in r else f"{'':>8}"
        extra = f"{(r['c_tap'] / reference - 1) * 100:7.2f}%" if reference else ""
        lines.append(f"{r['case']:<28}{r['q_m3s']:8.3f}{r['throat_reynolds']:11.0f}{r['dp_kinematic']:9.3f}"
                     f"{r['dp_relative_spread'] * 100:7.2f}%{r['c_tap']:8.4f}{ring}{extra}")
    return "\n".join(lines)
