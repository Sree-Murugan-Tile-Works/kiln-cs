"""Build, run and evaluate the nozzle CFD cases (plan: `project/nozzle-cfd-plan.md`, notes: `cfd/README.md`).

Run from the project root with the virtualenv active (Windows with WSL, OpenFOAM 12 as in `project/nozzle-cfd.md` section 4):

    python -m cfd.run_case validation            # step 3a: classical Venturi, published C 0.995 +-1 %
    python -m cfd.run_case axisym                # step 3c: the tunnel as an equivalent round nozzle
    python -m cfd.run_case tunnel                # step 3d: the full 3D clean tunnel
    python -m cfd.run_case tunnel --obstacles    # step 3e: with the corner plates and the flow grille
    python -m cfd.run_case collect               # re-evaluate every finished case folder into results_all.json
    ... --prepare-only                           # write the cases and stop (no WSL needed)

Cases are written to `cfd/out/<name>/` (git-ignored); results go to `cfd/out/results_<kind>.json`.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import yaml

from cfd import case, geometry, postprocess, profiles, wsl
from scan_studio.tunnel import load_spec
from tools import nozzle_analysis as na

OUT = Path(__file__).resolve().parent / "out"
GAS_TEMPERATURE_C = 139.0                 # median exhaust temperature in the old logs (2020 to 2026), project/nozzle-cfd.md
TUNNEL_FLOWS_M3S = (2.0, 3.2, 4.4)        # throat Reynolds number about 1.6e5 to 3.5e5, the logged range is 1.7e5 to 3.1e5
AXISYM_FLOWS_M3S = (2.0, 2.8, 3.6, 4.4, 5.2)
VENTURI_AIR_NU = 1.5e-5                   # air at about 20 degC
VENTURI_RE_D = (2.0e5, 3.5e5, 5.0e5)      # the standard covers 2e5 to 1e6 for a machined convergent
DEFAULT_PROCESSORS = 12                   # of 22 logical CPUs on the dev laptop; hybrid cores, so not all of them


LINE_FROM_MM, LINE_TO_MM, LINE_STEP_MM = 2900.0, 3900.0, 25.0     # wall pressure profile around the contraction and throat


def line_positions_mm() -> list[float]:
    count = int(round((LINE_TO_MM - LINE_FROM_MM) / LINE_STEP_MM)) + 1
    return [LINE_FROM_MM + i * LINE_STEP_MM for i in range(count)]


def kinematic_viscosity(temp_c: float = GAS_TEMPERATURE_C, molar_mass: float = na.DEFAULT_MOLAR_MASS) -> float:
    """nu = mu / rho for the gas at atmospheric pressure (air-like viscosity, ideal-gas density)."""
    density = na.ATMOSPHERE_PA * molar_mass / (na.R_UNIVERSAL * (temp_c + 273.15))
    return na.air_viscosity_pa_s(temp_c) / density


def load_taps_file() -> dict:
    return na.load_taps()


def case_name(kind: str, q: float, suffix: str = "") -> str:
    return f"{kind}_q{q:.2f}{('_' + suffix) if suffix else ''}".replace(".", "p")


def prepare_wedge(kind: str, profile: profiles.Profile, q: float, nu: float, iterations: int, suffix: str = "",
                  dx_m: float = 0.01, radial_cells: int = 30, wall_ratio: float = 0.3) -> Path:
    probes = [profiles.wall_tap_point(profile, profile.tap1_x, case.WEDGE_HALF_ANGLE_DEG),
              profiles.wall_tap_point(profile, profile.tap2_x, case.WEDGE_HALF_ANGLE_DEG)]
    extra = {"a1_m2": profile.a1_m2, "a2_m2": profile.a2_m2, "tap_index": {"p1": 0, "p2": 1}, "description": profile.description}
    if kind == "axisym":              # the pressure profile along the wall, for the tap-position sensitivity
        xs = [u * geometry.MM for u in line_positions_mm()]
        line = [profiles.wall_tap_point(profile, x, case.WEDGE_HALF_ANGLE_DEG) for x in xs]
        areas = [math.pi * profile.radius_at(x) ** 2 for x in xs]
        extra["wall_lines"] = {name: {"u_mm": line_positions_mm(), "area_m2": areas, "index": list(range(len(probes), len(probes) + len(xs)))}
                               for name in ("p1", "p2")}
        probes = probes + line
        extra["wall_lines"]["p2"]["index"] = extra["wall_lines"]["p1"]["index"]        # one azimuth in a wedge, one line
    setup = case.FlowSetup(q_m3s=q, nu=nu, inlet_area_m2=profile.inlet_area_m2, hydraulic_diameter_m=profile.hydraulic_diameter_m,
                           axis="x", iterations=iterations, probe_points_m=probes)
    path = OUT / case_name(kind, q, suffix)
    case.write_axisym_case(path, profile.points, setup, dx_m=dx_m, radial_cells=radial_cells, wall_ratio=wall_ratio, kind=kind,
                           extra=extra)
    return path


def prepare_tunnel(q: float, nu: float, spec: dict, taps: dict, *, throat_inside_mm: float, cell_mm: float, iterations: int,
                   processors: int, obstacles: bool, suffix: str = "") -> Path:
    domain = geometry.build_domain(spec, throat_inside_mm)
    areas = geometry.tap_areas_m2(spec, taps, throat_inside_mm)
    tunnel = geometry.spec_with_throat(spec, throat_inside_mm)
    points = geometry.tap_points_m(spec, taps)
    ring1 = geometry.ring_wall_points_m(tunnel, areas["u1_mm"])
    ring2 = geometry.ring_wall_points_m(tunnel, areas["u2_mm"])
    inlet = geometry.inner_polygon(tunnel, 0.0)
    hydraulic = 4 * inlet.area / inlet.length * geometry.MM
    us = line_positions_mm()
    line1 = geometry.wall_line_points_m(tunnel, (points["p1"][0], points["p1"][2]), us)
    line2 = geometry.wall_line_points_m(tunnel, (points["p2"][0], points["p2"][2]), us)
    areas_line = geometry.line_areas_m2(tunnel, us)
    setup = case.FlowSetup(q_m3s=q, nu=nu, inlet_area_m2=domain.inlet_area_m2, hydraulic_diameter_m=hydraulic, axis="y",
                           iterations=iterations, processors=processors,
                           probe_points_m=[points["p1"], points["p2"], *ring1, *ring2, *line1, *line2])
    kind = "tunnel_obstacles" if obstacles else "tunnel"
    path = OUT / case_name(kind, q, f"c{cell_mm:g}" + (f"_{suffix}" if suffix else ""))
    n, m = len(ring1), len(us)
    first = 2 + 2 * n
    case.write_tunnel_case(path, domain, setup, cell_mm=cell_mm, obstacles=geometry.obstacle_meshes(tunnel) if obstacles else None,
                           extra={"a1_m2": areas["a1_m2"], "a2_m2": areas["a2_m2"], "tap_index": {"p1": 0, "p2": 1},
                                  "ring_index": {"p1": list(range(2, 2 + n)), "p2": list(range(2 + n, 2 + 2 * n))},
                                  "wall_lines": {"p1": {"u_mm": us, "area_m2": areas_line, "index": list(range(first, first + m))},
                                                 "p2": {"u_mm": us, "area_m2": areas_line, "index": list(range(first + m, first + 2 * m))}},
                                  "throat_inside_mm": throat_inside_mm, "cell_mm": cell_mm, "obstacles": obstacles})
    return path


def execute(paths: list[Path], kind: str, prepare_only: bool, reference: float | None = None) -> list[dict]:
    """Run each prepared case in WSL, evaluate it, print a table and save `results_<kind>.json`."""
    if prepare_only:
        print("prepared:", *[p.name for p in paths], sep="\n  ")
        return []
    results = []
    for path in paths:
        print(f"running {path.name} ...", flush=True)
        code = wsl.run_case(path)
        if code != 0:
            print(f"  FAILED (exit {code}); see {path / 'log.wsl'} and the log.* files", file=sys.stderr)
            continue
        results.append(postprocess.analyse_case(path))
    if results:
        print(postprocess.format_table(results, reference))
        (OUT / f"results_{kind}.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results


def collect(out: Path = OUT) -> list[dict]:
    """Evaluate every finished case folder under `out` (the ones with samples) and save `results_all.json`.

    The per-run `results_<kind>.json` files only hold the latest run of a kind; this one is rebuilt from the case folders.
    """
    results = []
    for folder in sorted(out.iterdir()):
        if (folder / "case.json").is_file() and (folder / "postProcessing").is_dir():
            try:
                result = postprocess.analyse_case(folder)
            except (FileNotFoundError, ValueError) as exc:
                print(f"skipped {folder.name}: {exc}", file=sys.stderr)
                continue
            result["cell_mm"] = json.loads((folder / "case.json").read_text(encoding="utf-8")).get("cell_mm")
            results.append(result)
    (out / "results_all.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    for kind in sorted({r["kind"] for r in results}):
        print(f"\n[{kind}]")
        print(postprocess.format_table([r for r in results if r["kind"] == kind], profiles.VENTURI_C if kind == "venturi" else None))
    return results


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("kind", choices=("validation", "axisym", "tunnel", "collect"))
    parser.add_argument("--flows", type=float, nargs="+", help="flows in m3/s (validation: Reynolds numbers on the pipe diameter)")
    parser.add_argument("--iterations", type=int, default=None)
    parser.add_argument("--cell-mm", type=float, default=40.0, help="tunnel background cell size; wall cells are a quarter of it")
    parser.add_argument("--throat-inside-mm", type=float, default=na.OWNER_THROAT_INSIDE_MM)
    parser.add_argument("--dx-mm", type=float, default=10.0, help="wedge cases: axial cell length")
    parser.add_argument("--radial-cells", type=int, default=30, help="wedge cases: cells from the axis to the wall")
    parser.add_argument("--wall-ratio", type=float, default=0.3, help="wedge cases: wall cell size over axis cell size")
    parser.add_argument("--processors", type=int, default=DEFAULT_PROCESSORS)
    parser.add_argument("--obstacles", action="store_true", help="tunnel: add the corner plates and the flow grille (step 3e)")
    parser.add_argument("--suffix", default="")
    parser.add_argument("--prepare-only", action="store_true")
    args = parser.parse_args(argv)
    OUT.mkdir(parents=True, exist_ok=True)
    if args.kind == "collect":
        collect()
        return
    spec = load_spec()
    nu = kinematic_viscosity()
    wedge_mesh = (args.dx_mm * 1e-3, args.radial_cells, args.wall_ratio)

    if args.kind == "validation":
        profile = profiles.venturi_profile()
        flows = [re * math.pi * (2 * profile.inlet_radius) * VENTURI_AIR_NU / 4 for re in (args.flows or VENTURI_RE_D)]
        paths = [prepare_wedge("venturi", profile, q, VENTURI_AIR_NU, args.iterations or 3000, args.suffix, *wedge_mesh) for q in flows]
        execute(paths, "validation", args.prepare_only, profiles.VENTURI_C)
    elif args.kind == "axisym":
        taps = yaml.safe_load(Path(na.TAPS_FILE).read_text(encoding="utf-8"))
        profile = profiles.nozzle_profile(spec, taps, args.throat_inside_mm)
        paths = [prepare_wedge("axisym", profile, q, nu, args.iterations or 3000, args.suffix, *wedge_mesh) for q in (args.flows or AXISYM_FLOWS_M3S)]
        execute(paths, "axisym", args.prepare_only)
    else:
        taps = yaml.safe_load(Path(na.TAPS_FILE).read_text(encoding="utf-8"))
        paths = [prepare_tunnel(q, nu, spec, taps, throat_inside_mm=args.throat_inside_mm, cell_mm=args.cell_mm,
                                iterations=args.iterations or 1500, processors=args.processors, obstacles=args.obstacles,
                                suffix=args.suffix) for q in (args.flows or TUNNEL_FLOWS_M3S)]
        execute(paths, "tunnel_obstacles" if args.obstacles else "tunnel", args.prepare_only)


if __name__ == "__main__":
    main()
