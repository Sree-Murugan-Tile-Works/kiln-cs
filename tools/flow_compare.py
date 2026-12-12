"""The geometry-based flow formula next to the legacy one: lookup tables for both, Q values from the old logs, and plots.

Dev-machine analysis helper (nothing in the control daemon imports it, and `calc_pv` is not changed). Background:
`project/nozzle-cfd-results.md` (C, areas) and `project/flow-formula-comparison.md` (the write-up this script produces the
numbers and plots for).

Legacy (`fan-ctrl/calculation.py: calc_pv`, reconstructed in `tools/legacy_flow.py`)::

    Q = c * a2 * 1000 * sqrt( 2*Z*R*T1/M * k/(k-1) * (r**(2/k) - r**((k+1)/k)) )       c 0.7, a2 0.6096**2, M 89

Geometry-based (this module)::

    Q = C * A2 * E * sqrt( 2*Z*R*T1/M * k/(k-1) * (r**(2/k) - r**((k+1)/k)) )          C 0.72, A2 0.3739, M 0.0295 kg/mol
    E = 1 / sqrt(1 - (A2/A1)**2)

Both use ``r = (P2 + 101325) / (P1 + 101325)`` with gauge pressures, and ``T1 = T + 273``. The geometry-based value is in
m3/s at the inlet condition; the legacy one is an index about 15.8 times larger.

Lookup tables follow `project/hardware-overview.md` section 10.6.1: ``Q = H(P1 - P2) * G(T)``, with H a 12-point table of the formula at
T = 140 degC and P1 = 131 Pa, and G(T) = sqrt((T + 273) / 413) at 4 points; the PLC reads each with `APR(069)` (piecewise linear,
end value held outside the table) and multiplies.

Run from the project root (needs the old logs under ``data/kiln_fan_cs``, which are git-ignored)::

    python -m tools.flow_compare            # prints the tables and accuracy, writes the two PNGs in project/
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path

import numpy as np

from tools.legacy_flow import ATMOSPHERE_PA, KELVIN_OFFSET, LEGACY_CONSTANTS, legacy_flow

ROOT = Path(__file__).resolve().parents[1]
R_UNIVERSAL = 8.314462618

# Constants of the geometry-based formula, from project/nozzle-cfd-results.md. A1 is the flow area at the P1 tap (in the contraction),
# A2 at the P2 tap (the throat, 690 mm inside). C is the CFD discharge coefficient at the scan's tap positions. Molar mass is ASSUMED.
GEOMETRY_CONSTANTS = {"c": 0.72, "a1": 0.8907, "a2": 0.3739, "z": 1.0, "k": 1.4, "molar_mass": 0.0295}

# Table layout from hardware-overview.md 10.6.1.
DP_POINTS = (10.0, 12.5, 15.0, 17.5, 20.0, 25.0, 30.0, 35.0, 40.0, 50.0, 60.0, 70.0)
T_POINTS = (80.0, 140.0, 200.0, 260.0)
REFERENCE_T_C = 140.0
REFERENCE_P1_PA = 131.0
G_REFERENCE_K = 413.0                    # 140 + 273, so G(140) = 1


def geometry_flow(temp_c, p1_gauge_pa, p2_gauge_pa, *, constants: dict | None = None):
    """Flow from the nozzle geometry, in m3/s at the inlet condition. Scalars or numpy arrays; NaN where there is no real result."""
    const = {**GEOMETRY_CONSTANTS, **(constants or {})}
    temp_c, p1, p2 = (np.asarray(x, dtype=float) for x in (temp_c, p1_gauge_pa, p2_gauge_pa))
    abs1, abs2 = p1 + ATMOSPHERE_PA, p2 + ATMOSPHERE_PA
    k = const["k"]
    approach = 1.0 / math.sqrt(1.0 - (const["a2"] / const["a1"]) ** 2)
    with np.errstate(all="ignore"):
        ratio = abs2 / abs1
        spread = ratio ** (2 / k) - ratio ** ((k + 1) / k)
        energy = 2 * const["z"] * R_UNIVERSAL * (temp_c + KELVIN_OFFSET) / const["molar_mass"] * (k / (k - 1)) * spread
        flow = const["c"] * const["a2"] * approach * np.sqrt(energy)
    invalid = ~((abs1 > 0) & (abs2 > 0) & (ratio <= 1) & (energy >= 0))
    flow = np.where(invalid, np.nan, flow)
    return float(flow) if flow.ndim == 0 else flow


# ---- lookup tables ---------------------------------------------------------------------------------------------

def build_tables(flow, *, scale: float = 1.0, decimals: int = 4) -> dict:
    """{'dp': [...], 'h': [...], 't': [...], 'g': [...]} for a flow function `flow(temp_c, p1, p2)`; `scale` multiplies H."""
    h = [round(float(flow(REFERENCE_T_C, REFERENCE_P1_PA, REFERENCE_P1_PA - dp)) * scale, decimals) for dp in DP_POINTS]
    g = [round(math.sqrt((t + KELVIN_OFFSET) / G_REFERENCE_K), 4) for t in T_POINTS]
    return {"dp": list(DP_POINTS), "h": h, "t": list(T_POINTS), "g": g}


def table_flow(dp_pa, temp_c, tables: dict):
    """What the PLC computes: H and G by piecewise linear interpolation (the end value is held outside the table), then H * G."""
    return np.interp(dp_pa, tables["dp"], tables["h"]) * np.interp(temp_c, tables["t"], tables["g"])


def replay_error(flow, tables: dict, temp_c, p1, p2) -> dict:
    """Error of the table against the formula on the given minutes that fall inside the table: median, 99 % and worst, in percent."""
    dp = p1 - p2
    inside = (dp >= DP_POINTS[0]) & (dp <= DP_POINTS[-1]) & (temp_c >= T_POINTS[0]) & (temp_c <= T_POINTS[-1])
    exact = flow(temp_c[inside], p1[inside], p2[inside])
    good = np.isfinite(exact) & (exact > 0)
    error = np.abs(table_flow(dp[inside][good], temp_c[inside][good], tables) / exact[good] - 1.0) * 100.0
    return {"minutes": int(good.sum()), "median_pct": float(np.median(error)), "p99_pct": float(np.percentile(error, 99)),
            "worst_pct": float(error.max())}


def unit_factor(temp_c, p1, p2) -> float:
    """Median of legacy / geometry-based flow over the given minutes (the legacy value is this many times the m3/s value)."""
    return float(np.nanmedian(legacy_flow(temp_c, p1, p2) / geometry_flow(temp_c, p1, p2)))


# ---- the logs ----------------------------------------------------------------------------------------------------

def running_minutes() -> dict:
    """Valid, running minutes of the old LabVIEW logs: arrays time, temp, p1, p2, q (the logged flow)."""
    from tools import clean_logs, kiln_logs

    data = kiln_logs.load_labview()
    flags = clean_logs.flag_labview(data)
    mask = flags["running"] & flags["valid"]
    return {name: data[name][mask] for name in ("time", "temp", "p1", "p2", "q")}


# ---- plots -------------------------------------------------------------------------------------------------------

BLUE, ORANGE, AQUA, INK, MUTED = "#257de0", "#f47230", "#00b894", "#191919", "#666666"


def _style(ax) -> None:
    """Recessive grid and spines (dataviz rules)."""
    ax.grid(alpha=0.25, lw=0.6)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)


def plot_curves(path: Path, factor: float) -> None:
    """Flow against pressure drop for three temperatures: geometry-based (m3/s), legacy value, and their ratio. One y-axis per panel."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    dp = np.linspace(10, 70, 121)
    fig, axes = plt.subplots(1, 3, figsize=(14, 4.6))
    for temp, colour in ((100.0, BLUE), (139.0, ORANGE), (200.0, AQUA)):
        p2 = REFERENCE_P1_PA - dp
        axes[0].plot(dp, geometry_flow(temp, REFERENCE_P1_PA, p2), color=colour, lw=2, label=f"{temp:g} degC")
        axes[1].plot(dp, legacy_flow(temp, REFERENCE_P1_PA, p2), color=colour, lw=2, label=f"{temp:g} degC")
    ratio = legacy_flow(139.0, REFERENCE_P1_PA, REFERENCE_P1_PA - dp) / geometry_flow(139.0, REFERENCE_P1_PA, REFERENCE_P1_PA - dp)
    axes[2].plot(dp, ratio, color=INK, lw=2)
    axes[2].axhline(factor, color=MUTED, ls=":", lw=1)
    axes[2].set_ylim(factor * 0.97, factor * 1.03)
    axes[2].text(11, factor * 1.004, f"median over the old logs: {factor:.2f}", color=MUTED, fontsize=9)
    titles = ("Geometry-based formula", "Legacy formula (calc_pv)", "Legacy / geometry-based, T = 139 degC")
    labels = ("flow (m3/s at inlet condition)", "legacy flow value (index)", "ratio")
    for ax, title, label in zip(axes, titles, labels):
        ax.set_title(title, loc="left", fontsize=11, color=INK)
        ax.set_xlabel("P1 - P2 (Pa)")
        ax.set_ylabel(label)
        _style(ax)
    axes[0].legend(frameon=False, fontsize=9)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def plot_logs(path: Path, minutes: dict, tables_new: dict, tables_old: dict, factor: float, sample: int = 30000) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    t, p1, p2 = minutes["temp"], minutes["p1"], minutes["p2"]
    legacy, new = legacy_flow(t, p1, p2), geometry_flow(t, p1, p2)
    days = minutes["time"].astype("datetime64[D]")
    unique, start = np.unique(days, return_index=True)
    parts = np.split(np.arange(len(days)), start[1:])
    daily_legacy = np.array([np.nanmedian(legacy[i]) for i in parts])
    daily_new = np.array([np.nanmedian(new[i]) for i in parts])
    fig, ((top_l, top_r), (bot_l, bot_r)) = plt.subplots(2, 2, figsize=(13, 9))
    top_l.plot(unique, daily_new, color=BLUE, lw=0.9, label="geometry-based formula")
    top_l.plot(unique, daily_legacy / factor, color=ORANGE, lw=0.9, ls="--", label=f"legacy value / {factor:.2f}")
    top_l.set_ylabel("flow (m3/s), daily median of running minutes")
    top_l.set_title("Same days, both formulas, on one axis", loc="left", fontsize=11)
    top_l.legend(frameon=False)
    rng = np.random.default_rng(1)
    pick = rng.choice(len(legacy), size=min(sample, len(legacy)), replace=False)
    top_r.scatter(new[pick], legacy[pick], s=2, alpha=0.2, color=BLUE)
    top_r.set_xlabel("geometry-based flow (m3/s)")
    top_r.set_ylabel("legacy value")
    top_r.set_title(f"Same minutes ({len(pick):,} of {len(legacy):,}): a straight line, slope {factor:.2f}", loc="left", fontsize=11)
    logged = minutes["q"]
    ok = np.isfinite(legacy) & np.isfinite(logged) & (logged > 0)
    bot_l.hist((legacy[ok] / logged[ok] - 1) * 100, bins=np.linspace(-3, 3, 121), color=BLUE)
    bot_l.set_xlabel("reconstructed legacy formula against the logged q (%)")
    bot_l.set_ylabel("minutes")
    bot_l.set_title("The reconstructed legacy formula reproduces the old log", loc="left", fontsize=11)
    dp = p1 - p2
    inside = (dp >= DP_POINTS[0]) & (dp <= DP_POINTS[-1]) & (t >= T_POINTS[0]) & (t <= T_POINTS[-1]) & np.isfinite(new) & np.isfinite(legacy)
    err_new = (table_flow(dp[inside], t[inside], tables_new) / new[inside] - 1) * 100
    err_old = (table_flow(dp[inside], t[inside], tables_old) / legacy[inside] - 1) * 100
    bins = np.linspace(-0.6, 0.6, 121)
    bot_r.hist(err_old, bins=bins, alpha=0.6, label="legacy table", color=BLUE)
    bot_r.hist(err_new, bins=bins, alpha=0.6, label="geometry-based table", color=ORANGE)
    bot_r.set_xlabel("lookup table against its own formula (%)")
    bot_r.set_ylabel("minutes")
    bot_r.set_title("Lookup table error (12 + 4 points)", loc="left", fontsize=11)
    bot_r.legend(frameon=False)
    for ax in (top_l, top_r, bot_l, bot_r):
        _style(ax)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


# ---- command line ------------------------------------------------------------------------------------------------

def sample_grid(dps=(15, 20, 27, 35, 45), temps=(100.0, 139.0, 180.0)) -> list[dict]:
    """Flow from both formulas on a small grid (P1 = 131 Pa), for the write-up."""
    rows = []
    for temp in temps:
        for dp in dps:
            old, new = legacy_flow(temp, REFERENCE_P1_PA, REFERENCE_P1_PA - dp), geometry_flow(temp, REFERENCE_P1_PA, REFERENCE_P1_PA - dp)
            rows.append({"temp_c": temp, "dp_pa": dp, "legacy": old, "geometry_m3s": new, "ratio": old / new})
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, default=ROOT / "project", help="folder for the PNG files")
    args = parser.parse_args()
    minutes = running_minutes()
    t, p1, p2 = minutes["temp"], minutes["p1"], minutes["p2"]
    factor = unit_factor(t, p1, p2)
    old_tables = build_tables(lambda *a: legacy_flow(*a), decimals=2)
    new_tables = build_tables(geometry_flow)
    scaled_tables = build_tables(geometry_flow, scale=factor, decimals=2)
    print(f"running minutes: {len(t):,}; legacy / geometry median factor {factor:.3f}")
    for name, tables in (("legacy (H in logged units)", old_tables), ("geometry-based (H in m3/s)", new_tables),
                         (f"geometry-based in legacy units (x {factor:.2f})", scaled_tables)):
        print(f"\n{name}\n  dP: {tables['dp']}\n  H : {tables['h']}\n  T : {tables['t']}\n  G : {tables['g']}")
    print("\ntable error against its own formula (minutes inside the table)")
    print("  legacy   ", replay_error(lambda *a: legacy_flow(*a), old_tables, t, p1, p2))
    print("  geometry ", replay_error(geometry_flow, new_tables, t, p1, p2))
    print("\nsample grid (P1 = 131 Pa)")
    for row in sample_grid():
        print(f"  T {row['temp_c']:5.0f}  dP {row['dp_pa']:3.0f}  legacy {row['legacy']:7.2f}  geometry {row['geometry_m3s']:6.3f} m3/s  ratio {row['ratio']:.2f}")
    plot_curves(args.out / "flow-formula-curves.png", factor)
    plot_logs(args.out / "flow-formula-logs.png", minutes, new_tables, old_tables, factor)
    print(f"\nwrote {args.out / 'flow-formula-curves.png'} and {args.out / 'flow-formula-logs.png'}")


if __name__ == "__main__":
    main()
