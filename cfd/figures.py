"""Figures of what the nozzle CFD did and found, drawn from the finished cases in `cfd/out/` (dev machine only).

Run from the project root::

    python -m cfd.figures                    # writes project/cfd-figures/*.png
    python -m cfd.figures --out some/folder

The flow-field figures (02, 03) need the plane files in `cfd/out/<case>/fields/`, written by `cfd.wsl.sample_case`
(`python -m cfd.figures --sample` runs it for the main case first; it needs WSL with OpenFOAM and takes a minute).
Each figure's meaning is explained in `project/nozzle-cfd-figures.md`.

Pressures are shown in Pa: the solver works with kinematic pressure p/rho, multiplied here by RHO_KG_M3 (air-like at 139 degC).
Colours follow the project's data-visualisation palette: blue, orange and aqua for categories, one blue ramp for speed, and a
blue-grey-orange diverging ramp for pressure.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import numpy as np

from cfd import fields, geometry, postprocess, profiles
from cfd.run_case import GAS_TEMPERATURE_C
from scan_studio.tunnel import load_spec
from tools import nozzle_analysis as na

ROOT = Path(__file__).resolve().parents[1]
OUT_CASES = ROOT / "cfd" / "out"
DEFAULT_FIGURES = ROOT / "project" / "cfd-figures"
MAIN_CASE = "tunnel_q3p20_c40"
RHO_KG_M3 = 101325.0 * 0.0295 / (8.314462618 * (GAS_TEMPERATURE_C + 273.15))   # ideal gas, M = 29.5 g/mol, about 0.87
CELLS = {80: 240297, 60: 461597, 50: 738074, 40: 999765}                       # from the snappyHexMesh logs

BLUE, ORANGE, AQUA, INK, MUTED, GRID = "#257de0", "#f47230", "#00b894", "#191919", "#666666", "#d9d9d9"

# The sampled planes: name -> (point, normal) in metres. Flow runs along +y; the taps sit on the +z wall.
PLANES = {
    "mid_side": ((0.0, 0.0, -0.014), (0, 0, 1)),     # x-y plane through the throat centre
    "mid_top": ((0.023, 0.0, 0.0), (1, 0, 0)),       # y-z plane through the throat centre (shows the wall with the taps)
    "sec_inlet": ((0.0, 1.5, 0.0), (0, 1, 0)),
    "sec_p1": ((0.0, 3.1771, 0.0), (0, 1, 0)),
    "sec_p2": ((0.0, 3.6764, 0.0), (0, 1, 0)),
    "sec_throat": ((0.0, 3.73, 0.0), (0, 1, 0)),
    "sec_outlet": ((0.0, 5.0, 0.0), (0, 1, 0)),
}


def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 10, "axes.edgecolor": MUTED, "axes.labelcolor": INK, "text.color": INK,
                         "xtick.color": MUTED, "ytick.color": MUTED, "axes.titlesize": 11, "figure.facecolor": "white"})
    return plt


def _style(ax) -> None:
    ax.grid(alpha=0.35, lw=0.6, color=GRID)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)


def _speed_cmap():
    from matplotlib.colors import LinearSegmentedColormap
    return LinearSegmentedColormap.from_list("speed", ["#f1f6fd", "#9cc4f2", "#257de0", "#0b3d7a"])


def _pressure_cmap():
    from matplotlib.colors import LinearSegmentedColormap
    return LinearSegmentedColormap.from_list("pressure", ["#257de0", "#e8e8e8", "#f47230"])


def _case(name: str) -> dict:
    return json.loads((OUT_CASES / name / "case.json").read_text(encoding="utf-8"))


def _setup():
    spec = load_spec()
    taps = na.load_taps()
    tunnel = geometry.spec_with_throat(spec, na.OWNER_THROAT_INSIDE_MM)
    return spec, taps, tunnel


def _tap_positions(meta: dict) -> dict:
    p = meta["setup"]["probe_points_m"]
    return {"p1": p[meta["tap_index"]["p1"]], "p2": p[meta["tap_index"]["p2"]]}


# ---- 01 geometry -------------------------------------------------------------------------------------------------

def figure_geometry(out: Path) -> Path:
    plt = _plt()
    spec, taps, tunnel = _setup()
    u_p1, u_p2 = (na.tap_u_mm(spec, taps[k]) for k in ("p1", "p2"))
    areas_tap = geometry.tap_areas_m2(spec, taps, na.OWNER_THROAT_INSIDE_MM)
    us = list(np.arange(0.0, tunnel["length"] + 1, 10.0))
    areas = np.array(geometry.line_areas_m2(tunnel, us))
    fig = plt.figure(figsize=(15, 11))
    grid = fig.add_gridspec(4, 5, height_ratios=[1.0, 0.12, 1.0, 1.0], hspace=0.55, wspace=0.3)
    top = fig.add_subplot(grid[0, :])
    top.plot(np.array(us) / 1000, areas, color=BLUE, lw=2)
    top.set_ylabel("flow area (m2)")
    top.set_xlabel("distance along the tunnel u (m), flow to the right")
    top.set_title("a) Flow area along the tunnel (690 mm inside throat), with the two pressure taps", loc="left")
    for u, name, dx in ((u_p1, "P1", -0.55), (u_p2, "P2", 0.05)):
        top.axvline(u / 1000, color=ORANGE, lw=1.2, ls="--")
        top.text(u / 1000 + dx, areas.max() * 1.03, f"{name}  u = {u:.0f} mm", color=INK, fontsize=9)
    a1, a2 = areas_tap["a1_m2"], areas_tap["a2_m2"]
    top.annotate(f"A1 = {a1:.3f} m2 (flow area at the P1 tap, in the contraction)", (u_p1 / 1000, a1), xytext=(0.3, 0.55), fontsize=9,
                 arrowprops={"arrowstyle": "-", "color": MUTED})
    top.annotate(f"A2 = {a2:.3f} m2 (throat)", (3.73, a2), xytext=(4.2, 0.45), fontsize=9, arrowprops={"arrowstyle": "-", "color": MUTED})
    top.set_ylim(0, areas.max() * 1.15)
    _style(top)
    fig.text(0.125, 0.575, "b) Cross-sections of the inside flow space (the scan's throat is slightly off-centre; shapes are as scanned)", fontsize=11)
    stations = [(1500, "u = 1.5 m (square)"), (3177, "P1 tap"), (3400, "in the contraction"), (3676, "P2 tap (throat)"), (4300, "after the step (square)")]
    for i, (u, label) in enumerate(stations):
        ax = fig.add_subplot(grid[2, i])
        ring = geometry.inner_ring(tunnel, float(u)) / 1000.0            # the ring is in mm
        closed = np.vstack([ring, ring[:1]])
        ax.fill(closed[:, 0], closed[:, 1], color="#cfe2f8", ec=BLUE, lw=1.5)
        ax.set_aspect("equal")
        ax.set_title(label, fontsize=9, loc="left")
        ax.set_xlim(-0.6, 0.6)
        ax.set_ylim(-0.6, 0.6)
        ax.set_xlabel("x (m)", fontsize=8)
        if i == 0:
            ax.set_ylabel("z (m)", fontsize=8)
        _style(ax)
    nozzle = profiles.nozzle_profile(spec, taps, na.OWNER_THROAT_INSIDE_MM)
    xs, rs = (np.array(v) for v in zip(*nozzle.points))
    axis_profile = fig.add_subplot(grid[3, :3])
    axis_profile.fill_between(xs, rs, -rs, color="#cfe2f8")
    axis_profile.plot(xs, rs, color=BLUE, lw=1.5)
    axis_profile.plot(xs, -rs, color=BLUE, lw=1.5)
    axis_profile.set_title("c) Equivalent round nozzle (same area at every station), run as an axisymmetric wedge", loc="left", fontsize=10)
    axis_profile.set_xlabel("x (m)")
    axis_profile.set_ylabel("radius (m)")
    _style(axis_profile)
    vx, vr = (np.array(v) for v in zip(*profiles.venturi_profile().points))
    axis_v = fig.add_subplot(grid[3, 3:])
    axis_v.fill_between(vx, vr, -vr, color="#fde1d3")
    axis_v.plot(vx, vr, color=ORANGE, lw=1.5)
    axis_v.plot(vx, -vr, color=ORANGE, lw=1.5)
    axis_v.set_title("d) Validation Venturi (D 0.2 m, beta 0.65, published C 0.995)", loc="left", fontsize=10)
    axis_v.set_xlabel("x (m)")
    axis_v.set_ylabel("radius (m)")
    _style(axis_v)
    return _save(fig, out / "cfd-01-geometry.png")


# ---- 02, 03 flow fields ------------------------------------------------------------------------------------------

def _plane(case: str, name: str) -> fields.Plane:
    path = OUT_CASES / case / "fields" / f"{name}.vtk"
    if not path.is_file():
        raise FileNotFoundError(f"{path} is missing; run `python -m cfd.figures --sample` (needs WSL with OpenFOAM)")
    return fields.read_vtk(path)


def _contour(ax, plane: fields.Plane, axes: tuple, values: np.ndarray, levels, cmap, extend="neither"):
    from matplotlib.tri import Triangulation
    xy = plane.coords(axes)
    return ax.tricontourf(Triangulation(xy[:, 0], xy[:, 1], plane.triangles()), values, levels=levels, cmap=cmap, extend=extend)


def figure_flow_field(out: Path, case: str = MAIN_CASE) -> Path:
    plt = _plt()
    meta = _case(case)
    q = meta["setup"]["q_m3s"]
    taps = _tap_positions(meta)
    top, side = _plane(case, "mid_top"), _plane(case, "mid_side")
    vmax = float(np.ceil(max(fields.speed(top).max(), fields.speed(side).max())))
    speed_levels = np.linspace(0, vmax, 25)
    fig = plt.figure(figsize=(15, 10.5))
    grid = fig.add_gridspec(2, 2, height_ratios=[1.0, 1.9], hspace=0.22, wspace=0.34)
    axes = [fig.add_subplot(grid[0, :]), fig.add_subplot(grid[1, 0]), fig.add_subplot(grid[1, 1])]
    ax = axes[0]
    cs = _contour(ax, top, (1, 2), fields.speed(top), speed_levels, _speed_cmap())
    ax.set_title(f"a) Speed |U| on the plane through the throat centre (side view, taps on the top wall); Q = {q:g} m3/s", loc="left")
    ax.set_xlabel("distance along the tunnel y (m), flow to the right")
    ax.set_ylabel("z (m)")
    ax.set_aspect("equal")
    for name, pos in taps.items():
        ax.plot(pos[1], pos[2], marker="v", color=ORANGE, ms=8, mec="white", mew=1)
        ax.text(pos[1], pos[2] - 0.13, name.upper(), ha="center", fontsize=9)
    cb = fig.colorbar(cs, ax=ax, pad=0.01, fraction=0.025)
    cb.set_label("m/s")
    ax = axes[1]
    pressure = top.data["p"] * RHO_KG_M3
    limit = float(np.ceil(np.abs(pressure).max()))
    cs = _contour(ax, top, (1, 2), pressure, np.linspace(-limit, limit, 31), _pressure_cmap())
    ax.set_xlim(2.4, 4.6)
    ax.set_ylim(-0.6, 0.6)
    ax.set_title("b) Gauge pressure (Pa, outlet = 0), zoom on the nozzle", loc="left", fontsize=10)
    ax.set_xlabel("y (m)")
    ax.set_ylabel("z (m)")
    ax.set_aspect("equal")
    for name, pos in taps.items():
        ax.plot(pos[1], pos[2], marker="v", color=INK, ms=8, mec="white", mew=1)
        ax.text(pos[1], pos[2] + 0.07, name.upper(), ha="center", fontsize=9)
    cb = fig.colorbar(cs, ax=ax, pad=0.01, fraction=0.04)
    cb.set_label("Pa")
    ax = axes[2]
    cs = _contour(ax, side, (1, 0), fields.speed(side), speed_levels, _speed_cmap())
    ax.set_xlim(2.4, 4.6)
    ax.set_ylim(-0.6, 0.6)
    ax.set_title("c) Speed |U| seen from above (x-y): jet and wake behind the step", loc="left", fontsize=10)
    ax.set_xlabel("y (m)")
    ax.set_ylabel("x (m)")
    ax.set_aspect("equal")
    cb = fig.colorbar(cs, ax=ax, pad=0.01, fraction=0.04)
    cb.set_label("m/s")
    for a in axes:
        _style(a)
    return _save(fig, out / "cfd-02-flow-field.png")


def figure_sections(out: Path, case: str = MAIN_CASE) -> Path:
    plt = _plt()
    names = [("sec_inlet", "u = 1.5 m"), ("sec_p1", "P1 tap, u = 3.18 m"), ("sec_p2", "P2 tap, u = 3.68 m"),
             ("sec_throat", "throat, u = 3.73 m"), ("sec_outlet", "u = 5.0 m")]
    planes = [_plane(case, n) for n, _ in names]
    vmax = float(np.ceil(max(fields.speed(p).max() for p in planes)))
    fig, axes = plt.subplots(2, 5, figsize=(15, 6.8), gridspec_kw={"hspace": 0.35, "wspace": 0.25})
    for col, ((name, label), plane) in enumerate(zip(names, planes)):
        ax = axes[0, col]
        cs = _contour(ax, plane, (0, 2), fields.speed(plane), np.linspace(0, vmax, 25), _speed_cmap())
        ax.set_title(label, fontsize=10, loc="left")
        ax.set_aspect("equal")
        _style(ax)
        ax.set_xlabel("x (m)")
        if col == 0:
            ax.set_ylabel("speed |U|, z (m)")
        ax = axes[1, col]
        pressure = plane.data["p"] * RHO_KG_M3
        levels = np.linspace(pressure.min() - 1e-9, pressure.max() + 1e-9, 21)
        cp = _contour(ax, plane, (0, 2), pressure, levels, _pressure_cmap())
        ax.set_aspect("equal")
        _style(ax)
        ax.set_xlabel("x (m)")
        if col == 0:
            ax.set_ylabel("pressure (Pa), z (m)")
        cb = fig.colorbar(cp, ax=ax, orientation="horizontal", pad=0.22, fraction=0.06)
        from matplotlib.ticker import FormatStrFormatter
        cb.set_ticks(np.linspace(pressure.min(), pressure.max(), 3))     # exact end values: rounded ticks would stretch the axis
        cb.ax.xaxis.set_major_formatter(FormatStrFormatter("%.2f"))
        cb.ax.tick_params(labelsize=8)
    cbar = fig.colorbar(cs, ax=axes[0, :], pad=0.01, fraction=0.012)
    cbar.set_label("m/s (same scale in all five sections)")
    fig.suptitle("Cross-sections of the main case (Q = 3.2 m3/s): speed on top, pressure below (own scale in each)", x=0.01, ha="left", fontsize=12)
    return _save(fig, out / "cfd-03-cross-sections.png")


# ---- 04 wall pressure and tap sensitivity ------------------------------------------------------------------------

def figure_wall_pressure(out: Path, case: str = MAIN_CASE) -> Path:
    plt = _plt()
    spec, taps, tunnel = _setup()
    meta = _case(case)
    result = postprocess.analyse_case(OUT_CASES / case)
    times, pressures = postprocess.read_samples(OUT_CASES / case)
    mean, _ = postprocess.window_mean(times, pressures, meta["setup"]["average_last"])
    u_tap = {k: na.tap_u_mm(spec, taps[k]) for k in ("p1", "p2")}
    fig, axes = plt.subplots(2, 2, figsize=(14, 9), gridspec_kw={"hspace": 0.4, "wspace": 0.25})
    ax = axes[0, 0]
    for key, colour, label in (("p1", BLUE, "wall line through the P1 tap"), ("p2", ORANGE, "wall line through the P2 tap")):
        line = meta["wall_lines"][key]
        ax.plot(np.array(line["u_mm"]) / 1000, mean[line["index"]] * RHO_KG_M3, color=colour, lw=2, label=label)
    for key, name in (("p1", "P1"), ("p2", "P2")):
        ax.axvline(u_tap[key] / 1000, color=MUTED, ls="--", lw=1)
        ax.text(u_tap[key] / 1000 + 0.02, ax.get_ylim()[1] * 0.0 + 4, name, color=INK)
    ax.set_title("a) Wall pressure along the two tap lines (Pa)", loc="left")
    ax.set_xlabel("u (m)")
    ax.set_ylabel("gauge pressure (Pa)")
    ax.legend(frameon=False, fontsize=9, loc="lower left")
    _style(ax)
    ax = axes[1, 0]
    line = meta["wall_lines"]["p2"]
    ax.plot(np.array(line["u_mm"]) / 1000, line["area_m2"], color=BLUE, lw=2)
    ax.set_title("b) Flow area at the same stations (m2)", loc="left")
    ax.set_xlabel("u (m)")
    ax.set_ylabel("flow area (m2)")
    for key in ("p1", "p2"):
        ax.axvline(u_tap[key] / 1000, color=MUTED, ls="--", lw=1)
    _style(ax)
    ax = axes[0, 1]
    c2 = [(r["u_mm"], r["c"]) for r in result["c_vs_p2_position"] if 3600 <= r["u_mm"] <= 3900]
    ax.plot([u for u, _ in c2], [c for _, c in c2], color=ORANGE, lw=2, marker="o", ms=4)
    ax.axvline(u_tap["p2"], color=MUTED, ls="--", lw=1)
    ax.axhline(result["c_tap"], color=MUTED, ls=":", lw=1)
    ax.text(3780, result["c_tap"] - 0.03, f"dotted: C = {result['c_tap']:.3f} at the scan's P2 position", fontsize=9)
    ax.set_title("c) If the P2 tap were somewhere else (P1 fixed): C moves about 10 % per 25 mm", loc="left")
    ax.set_xlabel("P2 position u (mm)")
    ax.set_ylabel("discharge coefficient C")
    _style(ax)
    ax = axes[1, 1]
    c1 = [(r["u_mm"], r["c"]) for r in result["c_vs_p1_position"] if r["u_mm"] <= 3600]
    ax.plot([u for u, _ in c1], [c for _, c in c1], color=BLUE, lw=2, marker="o", ms=4)
    ax.axvline(u_tap["p1"], color=MUTED, ls="--", lw=1)
    ax.axhline(result["c_tap"], color=MUTED, ls=":", lw=1)
    ax.set_title("d) If the P1 tap were somewhere else (P2 fixed): a gentler change", loc="left")
    ax.set_xlabel("P1 position u (mm)")
    ax.set_ylabel("discharge coefficient C")
    _style(ax)
    return _save(fig, out / "cfd-04-wall-pressure-and-taps.png")


# ---- 05 convergence ----------------------------------------------------------------------------------------------

def residual_history(log_path: Path) -> dict:
    """{field: (iterations, initial residuals)} from a foamRun log; for p only the first solve of each iteration is used."""
    history: dict = {}
    seen: set = set()
    time = None
    for line in log_path.read_text(errors="replace").splitlines():
        if line.startswith("Time = "):
            time = float(line.split("=")[1].strip().rstrip("s"))
            seen = set()
            continue
        match = re.search(r"Solving for (\w+), Initial residual = ([0-9.eE+-]+)", line)
        if match and time is not None and match.group(1) not in seen:
            seen.add(match.group(1))
            history.setdefault(match.group(1), ([], []))
            history[match.group(1)][0].append(time)
            history[match.group(1)][1].append(float(match.group(2)))
    return {k: (np.array(t), np.array(v)) for k, (t, v) in history.items()}


def figure_convergence(out: Path) -> Path:
    plt = _plt()
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.8))
    ax = axes[0]
    history = residual_history(OUT_CASES / MAIN_CASE / "log.foamRun")
    for name, colour in (("Ux", BLUE), ("Uy", ORANGE), ("p", AQUA), ("k", "#6a4ce2")):
        if name in history:
            ax.semilogy(*history[name], color=colour, lw=1.4, label=name)
    ax.set_title("a) Solver residuals, main case (the normalised error each iteration)", loc="left", fontsize=10)
    ax.set_xlabel("iteration")
    ax.set_ylabel("initial residual")
    ax.legend(frameon=False, ncol=4, fontsize=9)
    _style(ax)
    ax = axes[1]
    for name, colour, label in (("tunnel_q2p00_c40", BLUE, "2.0 m3/s"), ("tunnel_q3p20_c40", ORANGE, "3.2 m3/s"), ("tunnel_q4p40_c40", AQUA, "4.4 m3/s")):
        meta = _case(name)
        times, pressures = postprocess.read_samples(OUT_CASES / name)
        q, a1, a2 = meta["setup"]["q_m3s"], meta["a1_m2"], meta["a2_m2"]
        drop = pressures[:, meta["tap_index"]["p1"]] - pressures[:, meta["tap_index"]["p2"]]
        keep = drop > 0                      # the first samples, before the pressure field exists, have no positive drop
        c = [postprocess.discharge_coefficient(q, a1, a2, d) for d in drop[keep]]
        ax.plot(times[keep], c, color=colour, lw=1.6, label=label)
    ax.axvspan(1300, 1500, color="#eeeeee", zorder=0)
    ax.text(1305, 0.775, "averaged", fontsize=9, color=MUTED)
    ax.set_ylim(0.65, 0.8)
    ax.set_title("b) C from the tap pressures as the run progresses (three flows)", loc="left", fontsize=10)
    ax.set_xlabel("iteration")
    ax.set_ylabel("discharge coefficient C")
    ax.legend(frameon=False, fontsize=9, loc="lower right", ncol=3)
    _style(ax)
    ax = axes[2]
    history = residual_history(OUT_CASES / "axisym_q3p60" / "log.foamRun")
    for name, colour in (("Ux", BLUE), ("Uy", ORANGE), ("p", AQUA)):
        if name in history:
            ax.semilogy(*history[name], color=colour, lw=1.4, label=name)
    ax.set_title("c) Residuals, axisymmetric case (3.6 m3/s)", loc="left", fontsize=10)
    ax.set_xlabel("iteration")
    ax.set_ylabel("initial residual")
    ax.legend(frameon=False, ncol=3, fontsize=9)
    _style(ax)
    fig.tight_layout()
    return _save(fig, out / "cfd-05-convergence.png")


# ---- 06 results --------------------------------------------------------------------------------------------------

def figure_results(out: Path) -> Path:
    plt = _plt()
    results = json.loads((OUT_CASES / "results_all.json").read_text(encoding="utf-8"))
    by_kind = lambda kind, key: sorted((r for r in results if r["kind"] == kind and key(r)), key=lambda r: r["q_m3s"])
    tunnel = by_kind("tunnel", lambda r: r["cell_mm"] == 40 and "obstacles" not in r["case"])
    axisym = [r for r in by_kind("axisym", lambda r: not r["case"].endswith("_lines"))]
    obstacles = [r for r in results if "obstacles" in r["case"]]
    fig, axes = plt.subplots(2, 2, figsize=(14, 9.5), gridspec_kw={"hspace": 0.4, "wspace": 0.28})
    ax = axes[0, 0]
    ax.plot([r["q_m3s"] for r in axisym], [r["c_tap"] for r in axisym], color=BLUE, marker="o", lw=2, label="equivalent round nozzle (axisymmetric)")
    ax.plot([r["q_m3s"] for r in tunnel], [r["c_tap"] for r in tunnel], color=ORANGE, marker="s", lw=2, label="the real tunnel shape (3D)")
    ax.plot([r["q_m3s"] for r in obstacles], [r["c_tap"] for r in obstacles], color=INK, marker="D", ls="none", label="3D with corner plates and grille")
    ax.axvspan(1.96, 2.92, color="#eef4fc", zorder=0)
    ax.text(1.98, 0.62, "logged range", fontsize=9, color=MUTED)
    ax.set_ylim(0.6, 0.85)
    ax.set_title("a) Discharge coefficient against flow: flat, about 0.72", loc="left")
    ax.set_xlabel("flow Q (m3/s)")
    ax.set_ylabel("C at the taps")
    ax.legend(frameon=False, fontsize=9, loc="upper right")
    _style(ax)
    ax = axes[0, 1]
    q = np.array([r["q_m3s"] for r in tunnel])
    dp = np.array([r["dp_kinematic"] * RHO_KG_M3 for r in tunnel])
    ax.plot(q, dp, color=ORANGE, marker="s", lw=0, label="CFD (3D)")
    qq = np.linspace(1.5, 5.0, 50)
    ax.plot(qq, dp[1] * (qq / q[1]) ** 2, color=MUTED, ls="--", lw=1.2, label="dP proportional to Q squared")
    ax.set_title("b) Pressure drop P1 - P2 against flow", loc="left")
    ax.set_xlabel("flow Q (m3/s)")
    ax.set_ylabel("P1 - P2 (Pa)")
    ax.legend(frameon=False, fontsize=9)
    _style(ax)
    ax = axes[1, 0]
    cells = sorted(CELLS)
    mesh = {mm: next(r for r in results if r["case"] == f"tunnel_q3p20_c{mm}") for mm in cells}
    ax.plot([CELLS[m] / 1e6 for m in cells], [mesh[m]["c_tap"] for m in cells], color=ORANGE, marker="o", lw=2, label="C at the taps")
    ax.plot([CELLS[m] / 1e6 for m in cells], [mesh[m]["c_ring"] for m in cells], color=BLUE, marker="s", lw=1.5, ls="--", label="C from the ring average")
    for m in cells:
        ax.annotate(f"{m} mm", (CELLS[m] / 1e6, mesh[m]["c_tap"]), textcoords="offset points", xytext=(6, 6), fontsize=9)
    ax.set_title("c) Mesh sensitivity (3.2 m3/s): the three finest meshes agree within 1.3 %", loc="left")
    ax.set_xlabel("cells (millions)")
    ax.set_ylabel("discharge coefficient C")
    ax.set_ylim(0.69, 0.75)
    ax.legend(frameon=False, fontsize=9)
    _style(ax)
    ax = axes[1, 1]
    venturi = [r for r in results if r["kind"] == "venturi"]
    main = sorted((r for r in venturi if r["case"].count("_") == 1), key=lambda r: r["reynolds_inlet_diameter"])
    ax.axhspan(0.995 * 0.99, 0.995 * 1.01, color="#fde1d3", label="published 0.995 +-1 %")
    ax.axhline(0.995, color=ORANGE, lw=1)
    ax.plot([r["reynolds_inlet_diameter"] for r in main], [r["c_tap"] for r in main], color=BLUE, marker="o", lw=2, label="CFD, medium mesh")
    for r in venturi:
        if r["case"].endswith(("coarse", "fine")):
            ax.plot(r["reynolds_inlet_diameter"], r["c_tap"], marker="^" if r["case"].endswith("fine") else "v", color=INK, ls="none",
                    label=("finer mesh" if r["case"].endswith("fine") else "coarser mesh"))
    ax.set_ylim(0.95, 1.01)
    ax.set_title("d) Validation on a classical Venturi: 1.4 to 1.8 % low", loc="left")
    ax.set_xlabel("Reynolds number on the pipe diameter")
    ax.set_ylabel("discharge coefficient C")
    ax.legend(frameon=False, fontsize=9, loc="lower right")
    _style(ax)
    return _save(fig, out / "cfd-06-results.png")


def _save(fig, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=130, bbox_inches="tight")
    import matplotlib.pyplot as plt
    plt.close(fig)
    return path


FIGURES = (figure_geometry, figure_flow_field, figure_sections, figure_wall_pressure, figure_convergence, figure_results)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_FIGURES, help="folder for the PNG files")
    parser.add_argument("--sample", action="store_true", help="first cut the planes from the main case in WSL (needed once)")
    args = parser.parse_args()
    if args.sample:
        from cfd.wsl import sample_case
        sample_case(OUT_CASES / MAIN_CASE, PLANES, processors=12, timeout_s=1800)
    for draw in FIGURES:
        print("wrote", draw(args.out))


if __name__ == "__main__":
    main()
