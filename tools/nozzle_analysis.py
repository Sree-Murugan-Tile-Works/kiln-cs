"""Derive the nozzle flow equation from the duct geometry and compare it with the legacy flow value.

Dev-machine analysis helper: nothing in the control daemon imports it, and it never changes ``calc_pv``
(the legacy formula is a recalibration decision for the owner; see ``project/nozzle-cfd.md``).

What it does
------------
1. Reads the clean tunnel model (``scan_studio/model/tunnel.yaml``) and the P1 / P2 tap positions
   (``scan_studio/scan/taps.yaml``) and finds the INSIDE flow area at each tap (outline from the model,
   minus the wall thickness).
2. For two throat sizes (the owner's 690 mm INSIDE diameter, confirmed 2026-12-12, and the scan's roughly 623 mm outline) it evaluates the
   physics-derived volumetric flow at the inlet condition, for a compressible isentropic nozzle with the
   approach-velocity factor::

       Q_ideal = A2 * E * sqrt( 2 * Z*R*T1/M * k/(k-1) * ( r**(2/k) - r**((k+1)/k) ) )
       E       = 1 / sqrt(1 - beta**4 * r**(2/k)),   beta**2 = A2 / A1,   r = P2 / P1 (absolute)

   The real flow is ``C * Q_ideal``; C, the discharge coefficient, is the one thing geometry cannot give.
3. For each logged row (``tests/fan_ctrl/golden_flow_points.csv``: real readings with the flow the old system
   logged) it prints the ratio ``K = q_logged / Q_ideal``. K is the lumped factor "unit scaling x C" that the
   legacy constants hide. It also prints the throat velocity and Reynolds number, which are the targets for a
   CFD run.

What it cannot do: the legacy formula has the same shape as ``Q_ideal`` (only E is missing), so K is nearly
constant by construction and the logs alone cannot split it into a unit factor and C. A reference measurement
or CFD is needed for C.

Run from the project root::

    python -m tools.nozzle_analysis [--molar-mass 0.0295] [--k 1.4] [--json out.json]
"""

from __future__ import annotations

import argparse
import copy
import csv
import json
import math
from pathlib import Path

import yaml
from shapely.geometry import Polygon

from scan_studio.tunnel import load_spec, ring_at

ROOT = Path(__file__).resolve().parents[1]
TAPS_FILE = ROOT / "scan_studio" / "scan" / "taps.yaml"
TUNNEL_ANALYSIS_FILE = ROOT / "scan_studio" / "out" / "tunnel_analysis.json"
GOLDEN_FILE = ROOT / "tests" / "fan_ctrl" / "golden_flow_points.csv"

R_UNIVERSAL = 8.314462618       # J/(mol K)
ATMOSPHERE_PA = 101325.0        # the legacy system adds this to gauge pressures (calculation.ATMOSPHERE_PA)
KELVIN_OFFSET = 273.0           # the legacy system uses degC + 273 (calculation.KELVIN_OFFSET)
MM_PER_M = 1000.0
# ASSUMED: flue gas treated as an ideal gas with a molar mass close to air. A wood-fired kiln's flue gas is a
# little heavier because of CO2 and water vapour; change it with --molar-mass when the gas analysis is known.
DEFAULT_MOLAR_MASS = 0.0295     # kg/mol
DEFAULT_K = 1.4                 # same as the legacy formula, so the comparison is like for like
DEFAULT_Z = 1.0
YAML_THROAT_DIAMETER_MM = 690.0   # the throat diameter written in tunnel.yaml; the code uses it to find the throat sections
OWNER_THROAT_INSIDE_MM = 690.0    # owner, 2026-12-12: 690 mm is the INSIDE (flow) diameter; tunnel.yaml still uses it as an outline


def load_taps(path: Path = TAPS_FILE) -> dict:
    """The tap positions {'p1': [x, y, z], 'p2': [x, y, z]} in scan model millimetres."""
    taps = yaml.safe_load(path.read_text(encoding="utf-8"))
    for name in ("p1", "p2"):
        if name not in taps or len(taps[name]) != 3:
            raise ValueError(f"{path.name}: tap '{name}' must be a list of x, y, z")
    return taps


def scan_throat_outline_mm(path: Path = TUNNEL_ANALYSIS_FILE) -> float:
    """The throat's outside diameter read from the cleaned scan (written by `python -m scan_studio.analyse`)."""
    findings = json.loads(path.read_text(encoding="utf-8"))["findings"]
    for finding in findings:
        if finding["name"].startswith("throat diameter"):
            return float(finding["scan"])
    raise ValueError(f"{path.name} has no 'throat diameter' finding")


def tap_u_mm(spec: dict, tap_xyz: list) -> float:
    """Distance along the tunnel from its start face (the yaml's u) for a tap given in scan millimetres."""
    u = tap_xyz[1] - spec["start_scan_y"]
    if not 0.0 <= u <= spec["length"]:
        raise ValueError(f"tap at scan y {tap_xyz[1]} is outside the tunnel (u = {u:.1f} mm)")
    return u


def with_throat_outline(spec: dict, outline_mm: float) -> dict:
    """A copy of the spec whose throat sections (the ones with the yaml's throat diameter) use another outline."""
    changed = copy.deepcopy(spec)
    for section in changed["sections"]:
        if section["shape"] == "circle" and section["diameter"] == YAML_THROAT_DIAMETER_MM:
            section["diameter"] = outline_mm
    return changed


def inside_flow_area_m2(spec: dict, u_mm: float) -> float:
    """Flow area at u: the outline at u, moved in by the wall thickness (sharp corners kept), in m2."""
    outline = Polygon(ring_at(spec, u_mm))
    inside = outline.buffer(-spec["wall"], join_style="mitre")
    return inside.area / MM_PER_M ** 2


def air_viscosity_pa_s(temp_c: float) -> float:
    """Dynamic viscosity by Sutherland's law (air; flue gas is close enough for a Reynolds number)."""
    t = temp_c + 273.15
    return 1.716e-5 * (t / 273.15) ** 1.5 * (273.15 + 110.4) / (t + 110.4)


def ideal_flow(p1_gauge_pa: float, p2_gauge_pa: float, temp_c: float, a1_m2: float, a2_m2: float, *,
               k: float = DEFAULT_K, molar_mass: float = DEFAULT_MOLAR_MASS, z: float = DEFAULT_Z) -> dict:
    """The physics-derived flow (C = 1) at the inlet condition. Raises ValueError where there is no real result."""
    abs1 = p1_gauge_pa + ATMOSPHERE_PA
    abs2 = p2_gauge_pa + ATMOSPHERE_PA
    if abs1 <= 0 or abs2 <= 0:
        raise ValueError("absolute pressures must be positive")
    ratio = abs2 / abs1
    if not 0.0 < ratio <= 1.0:
        raise ValueError(f"pressure ratio {ratio:.6f} is outside (0, 1]")
    if a2_m2 >= a1_m2:
        raise ValueError("the throat must be smaller than the upstream area")
    t1 = temp_c + KELVIN_OFFSET
    spread = ratio ** (2 / k) - ratio ** ((k + 1) / k)
    velocity_term = 2 * z * R_UNIVERSAL * t1 / molar_mass * (k / (k - 1)) * spread
    beta4 = (a2_m2 / a1_m2) ** 2
    approach = 1.0 / math.sqrt(1.0 - beta4 * ratio ** (2 / k))
    q_m3s = a2_m2 * approach * math.sqrt(velocity_term)
    density = abs1 * molar_mass / (z * R_UNIVERSAL * t1)
    return {"q_m3s": q_m3s, "approach_factor": approach, "ratio": ratio, "density_kg_m3": density,
            "mass_flow_kg_s": q_m3s * density}


def throat_reynolds(q_m3s: float, a2_m2: float, density: float, temp_c: float) -> tuple[float, float]:
    """(throat velocity in m/s, Reynolds number on the throat diameter), using the inlet density as an estimate."""
    diameter = math.sqrt(4 * a2_m2 / math.pi)
    velocity = q_m3s / a2_m2
    return velocity, density * velocity * diameter / air_viscosity_pa_s(temp_c)


def load_golden(path: Path = GOLDEN_FILE) -> list[dict]:
    with open(path, newline="") as handle:
        return [{key: (value if key == "when" else float(value)) for key, value in row.items()}
                for row in csv.DictReader(handle)]


def analyse(*, k: float = DEFAULT_K, molar_mass: float = DEFAULT_MOLAR_MASS, taps: dict | None = None,
            scan_outline_mm: float | None = None) -> dict:
    """The full result as a JSON-ready dict: geometry per throat variant and K for each logged row.

    ``taps`` and ``scan_outline_mm`` default to the local scan files (both are git-ignored); tests pass their own.
    """
    spec = load_spec()
    taps = taps if taps is not None else load_taps()
    scan_outline_mm = scan_outline_mm if scan_outline_mm is not None else scan_throat_outline_mm()
    u1, u2 = tap_u_mm(spec, taps["p1"]), tap_u_mm(spec, taps["p2"])
    variants = {"owner_690_inside": OWNER_THROAT_INSIDE_MM + 2 * spec["wall"], "scan_outline": scan_outline_mm}
    rows = load_golden()
    result = {"assumptions": {"k": k, "molar_mass_kg_per_mol": molar_mass, "z": DEFAULT_Z, "wall_mm": spec["wall"]},
              "taps_u_mm": {"p1": round(u1, 1), "p2": round(u2, 1)}, "variants": {}}
    for name, outline in variants.items():
        variant = with_throat_outline(spec, outline)
        a1, a2 = inside_flow_area_m2(variant, u1), inside_flow_area_m2(variant, u2)
        per_row = []
        for row in rows:
            ideal = ideal_flow(row["p1_pa"], row["p2_pa"], row["temp_c"], a1, a2, k=k, molar_mass=molar_mass)
            velocity, reynolds = throat_reynolds(ideal["q_m3s"], a2, ideal["density_kg_m3"], row["temp_c"])
            per_row.append({"when": row["when"], "temp_c": row["temp_c"], "p1_pa": row["p1_pa"], "p2_pa": row["p2_pa"],
                            "q_logged": row["q_logged"], "q_ideal_m3s": ideal["q_m3s"],
                            "approach_factor": ideal["approach_factor"], "k_lumped": row["q_logged"] / ideal["q_m3s"],
                            "throat_velocity_m_s": velocity, "throat_reynolds": reynolds})
        lumped = [r["k_lumped"] for r in per_row]
        result["variants"][name] = {
            "throat_outline_mm": outline, "a1_m2": a1, "a2_m2": a2, "beta": math.sqrt(a2 / a1),
            "throat_inside_diameter_mm": math.sqrt(4 * a2 / math.pi) * MM_PER_M,
            "k_lumped_mean": sum(lumped) / len(lumped), "k_lumped_min": min(lumped), "k_lumped_max": max(lumped),
            "rows": per_row}
    return result


def format_report(result: dict) -> str:
    lines = ["Nozzle flow from geometry (C = 1) against the legacy logged flow", ""]
    gas = result["assumptions"]
    lines.append(f"Assumed gas: k = {gas['k']}, M = {gas['molar_mass_kg_per_mol'] * 1000:.1f} g/mol, Z = {gas['z']}; "
                 f"wall {gas['wall_mm']} mm")
    lines.append(f"Taps along the tunnel: P1 at u = {result['taps_u_mm']['p1']} mm, P2 at u = {result['taps_u_mm']['p2']} mm")
    for name, v in result["variants"].items():
        lines += ["", f"--- throat variant '{name}': outline {v['throat_outline_mm']:.1f} mm, "
                      f"inside diameter {v['throat_inside_diameter_mm']:.1f} mm ---",
                  f"A1 (at P1) = {v['a1_m2']:.4f} m2   A2 (at P2) = {v['a2_m2']:.4f} m2   beta = {v['beta']:.3f}",
                  f"{'when':<18}{'T degC':>8}{'dP Pa':>8}{'q_logged':>10}{'Q_ideal m3/s':>14}{'E':>7}{'K':>9}{'v m/s':>8}{'Re':>10}"]
        for r in v["rows"]:
            lines.append(f"{r['when']:<18}{r['temp_c']:>8.1f}{r['p1_pa'] - r['p2_pa']:>8.1f}{r['q_logged']:>10.2f}"
                         f"{r['q_ideal_m3s']:>14.3f}{r['approach_factor']:>7.3f}{r['k_lumped']:>9.2f}"
                         f"{r['throat_velocity_m_s']:>8.2f}{r['throat_reynolds']:>10.0f}")
        lines.append(f"K = q_logged / Q_ideal: mean {v['k_lumped_mean']:.2f}, range {v['k_lumped_min']:.2f} to {v['k_lumped_max']:.2f}")
    lines += ["", "K is (unit scaling x C). The legacy formula has the same shape as Q_ideal, so K barely moves; the logs",
              "cannot split it into a unit factor and C. Use CFD or a reference measurement for C."]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--molar-mass", type=float, default=DEFAULT_MOLAR_MASS, help="gas molar mass in kg/mol")
    parser.add_argument("--k", type=float, default=DEFAULT_K, help="specific heat ratio")
    parser.add_argument("--json", type=Path, help="also write the full result to this file")
    args = parser.parse_args()
    result = analyse(k=args.k, molar_mass=args.molar_mass)
    print(format_report(result))
    if args.json:
        args.json.write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
