"""Stage S1: read the cleaned scan along the tunnel and compare what it shows with the owner's numbers.

    python -m scan_studio.analyse        # prints the table, writes scan_studio/out/tunnel_analysis.json

The scan is cut every `step_mm` along the tunnel (scan y; `u` = y - start_scan_y). At each cut the biggest outline gives
the area, the bounding box and its centre; the number of pieces and open lines show where the scan has gaps. The
findings (slot, end of the square, big circle, throat, step back, centre line, bumps on the sides) are read from that
profile and set next to the numbers in `model/tunnel.yaml`. The scan shows only the OUTSIDE surface, so it cannot see
inside corners (the strips) at all: those are reported as candidates only.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import trimesh
from scipy.ndimage import median_filter
from scipy.signal import find_peaks
from shapely.geometry import Polygon

from .scan import Scan, ScanError, _plane_polygons, _to_3d, load_scan
from .tunnel import DEFAULT_SPEC, load_spec, square_spans

DEFAULT_STEP_MM = 20.0
COLLAPSE_FRACTION = 0.5      # a cut with less than this share of the straight area is a gap (the slot)
BUMP_MM = 40.0               # a side that sticks out this far beyond its usual place is a bump
MESSY_PIECES = 4             # a cut in this many pieces or more is "messy" (the scan is torn there)
MIN_STRAIGHT_CUTS = 5        # fewer clean straight cuts than this: the scan is not the tunnel
MIN_RUN_MM = 40.0            # a bump or a messy zone shorter than this is ignored
BUMP_WINDOW_MM = 1000.0      # a side is compared with its median over this length, so a slow drift (a turned scan) is not a bump
THROAT_MARGIN_MM = 500.0     # the throat is searched this far either side of the circles in tunnel.yaml (the slot gap is smaller still)
FLAT_TOP = 0.9995            # the next cut still counts as the same flat top above this share of the area
TOP_BAND_MM = 120.0          # faces this close to the top count as the top plate
DOME_MM = 55.0               # a part of the top plate this far above the plate is the dome the scan makes over a hole
EMPTY_SHARE = 0.08           # a 10 mm strip across the top plate with less than this share of the usual surface is empty
TOP_SAMPLES = 800_000
PEAK_PROMINENCE = 0.005      # the square ends at the last peak in the area before the throat that stands out by this share of the straight area


def profile(scan: Scan, start_y: float, length: float, step_mm: float = DEFAULT_STEP_MM) -> list:
    """One dict per cut: u, area, bounding box x0 x1 z0 z1, pieces, open lines (area 0 when nothing closed)."""
    normal = np.array([0.0, 1.0, 0.0])
    rows = []
    for u in np.arange(0.0, length + 1e-9, step_mm):
        polygons, to_3d, open_paths = _plane_polygons(scan.geometry, normal * (start_y + u), normal)
        row = {"u": float(u), "area": 0.0, "x0": 0.0, "x1": 0.0, "z0": 0.0, "z1": 0.0, "pieces": len(polygons), "open": open_paths}
        if polygons:
            biggest = Polygon(max(polygons, key=lambda p: Polygon(p.exterior).area).exterior)
            points = np.array(_to_3d(biggest.exterior.coords, to_3d))
            row.update(area=float(biggest.area), x0=float(points[:, 0].min()), x1=float(points[:, 0].max()),
                       z0=float(points[:, 2].min()), z1=float(points[:, 2].max()))
        rows.append(row)
    return rows


def _runs(flags: np.ndarray, us: np.ndarray, step: float, min_len: float = 0.0, join: float = 0.0) -> list:
    """(u_from, u_to) of each run of True in `flags`; gaps up to `join` mm are bridged; runs shorter than `min_len` dropped."""
    runs, start = [], None
    for i, flag in enumerate(flags):
        if flag and start is None:
            start = i
        if start is not None and (not flag or i == len(flags) - 1):
            end = i if flag else i - 1
            if runs and us[start] - runs[-1][1] <= join + step:
                runs[-1] = (runs[-1][0], float(us[end]))
            else:
                runs.append((float(us[start]), float(us[end])))
            start = None
    return [r for r in runs if r[1] - r[0] + step >= min_len]


def _equivalent_diameter(area: np.ndarray) -> np.ndarray:
    return np.sqrt(4 * np.maximum(area, 0) / np.pi)


def _finding(name: str, scan_value, owner_value=None, unit: str = "mm", note: str = "") -> dict:
    finding = {"name": name, "scan": scan_value, "owner": owner_value, "unit": unit, "note": note}
    if isinstance(scan_value, (int, float)) and isinstance(owner_value, (int, float)):
        finding["difference"] = round(float(scan_value - owner_value), 1)
    return finding


def analyse_profile(rows: list, spec: dict, step_mm: float) -> dict:
    """The findings read from a profile (see the module doc). Pure numbers in, numbers out."""
    us = np.array([r["u"] for r in rows])
    area = np.array([r["area"] for r in rows])
    x0, x1, z0, z1 = (np.array([r[k] for r in rows]) for k in ("x0", "x1", "z0", "z1"))
    pieces, size = np.array([r["pieces"] for r in rows]), spec["size"]
    first_change = next(s["u"] for s in spec["sections"] if s["shape"] != "square")
    reference = (us < first_change) & (area > 0)
    straight_area = float(np.median(area[reference]))
    findings = []
    ok = reference & (area > 0.95 * straight_area)           # the clean straight cuts: no gap, no dip
    if ok.sum() < MIN_STRAIGHT_CUTS:
        raise ScanError(f"the scan does not look like this tunnel: only {int(ok.sum())} clean straight cuts before u = {first_change:g} "
                        f"(check start_scan_y and the sections in tunnel.yaml)")
    findings.append(_finding("tunnel width, outside (median)", round(float(np.median((x1 - x0)[ok])), 1), size, note="the scan shows the outside; welds and flanges add a little"))
    findings.append(_finding("tunnel size from the area (square root of the median straight area)", round(float(np.sqrt(straight_area)), 1), size,
                             note="the area counts the corners as sharp; a bounding box also counts bumps"))
    findings.append(_finding("tunnel height, outside (median)", round(float(np.median((z1 - z0)[ok])), 1), size))
    centre = [round(float(np.median(((x0 + x1) / 2)[ok])), 1), round(float(np.median(((z0 + z1) / 2)[ok])), 1)]
    findings.append(_finding("centre line x, z in the scan frame", centre, spec["axis_scan_xz"]))
    slope = np.polyfit(us[ok], ((x0 + x1) / 2)[ok], 1)[0]
    findings.append(_finding("tunnel axis turned about z (degrees, from the centre drift along the straight part)", round(float(np.degrees(np.arctan(slope))), 2), 0.0, "deg",
                             note="a turned scan: the cuts are square to scan y, not to the tunnel"))
    if spec["slot"]:
        gap = _runs((area < COLLAPSE_FRACTION * straight_area) & (us < first_change), us, step_mm, MIN_RUN_MM)
        if gap:
            slot_from, slot_to = gap[0][0], gap[-1][1]
            findings.append(_finding("slot gap in the scan, from", slot_from, spec["slot"]["u_from"]))
            findings.append(_finding("slot gap in the scan, to", slot_to, spec["slot"]["u_from"] + spec["slot"]["length"],
                                     note="the gap is wider than the slot: the scan also loses the edges and the grille frame"))
            findings.append(_finding("slot gap in the scan, centre", (slot_from + slot_to) / 2, spec["slot"]["u_from"] + spec["slot"]["length"] / 2))
        else:
            findings.append(_finding("slot gap in the scan", None, spec["slot"]["u_from"], note="no collapsed cut found"))
    circles = [s["u"] for s in spec["sections"] if s["shape"] == "circle"]
    window = (us >= min(circles) - THROAT_MARGIN_MM) & (us <= max(circles) + THROAT_MARGIN_MM) & (area > 0)
    if not window.any():
        raise ScanError("the scan has no closed cut where the circles should be (check the sections in tunnel.yaml)")
    throat_index = int(np.argmin(np.where(window, area, np.inf)))
    throat_area = area[throat_index]
    peaks, _ = find_peaks(area[: throat_index + 1], prominence=PEAK_PROMINENCE * straight_area)
    start = int(peaks[-1]) if len(peaks) else 0               # after the last peak the area only falls: the square turns into the circle
    while start + 1 < throat_index and area[start + 1] >= area[start] * FLAT_TOP:     # a flat top counts to its far end
        start += 1
    square_end = [a["u"] for a, b in zip(spec["sections"], spec["sections"][1:]) if a["shape"] == "square" and b["shape"] != "square"][0]
    findings.append(_finding("end of the square (transition starts)", float(us[start]), square_end))
    big = next(s for s in spec["sections"] if s["shape"] == "circle")
    diameter = _equivalent_diameter(area)
    circle_at = next((i for i in range(start, throat_index) if diameter[i] <= big["diameter"] * 1.0), None)
    if circle_at is not None:
        findings.append(_finding("big circle reached", float(us[circle_at]), big["u"]))
        findings.append(_finding("big circle diameter (from area)", round(float(diameter[circle_at]), 1), big["diameter"]))
    small = [s for s in spec["sections"] if s["shape"] == "circle"][-1]
    in_throat = (area <= 1.05 * throat_area) & (us >= us[start])
    run = next((r for r in _runs(in_throat, us, step_mm) if r[0] <= us[throat_index] <= r[1]), None)
    if run is None:
        raise ScanError("the smallest cut near the circles is not a throat (check the sections in tunnel.yaml)")
    middle = int(np.argmin(np.abs(us - (run[0] + run[1]) / 2)))
    throat_us = [s["u"] for s in spec["sections"] if s["diameter"] == small["diameter"]]
    findings.append(_finding("throat from (area within 5 % of the smallest)", run[0], throat_us[0]))
    findings.append(_finding("throat to (area within 5 % of the smallest)", run[1], throat_us[-1]))
    findings.append(_finding("throat diameter (from area, outside)", round(float(diameter[throat_index]), 1), small["diameter"],
                             note="the scan shows the outside, so the real inside diameter is smaller still"))
    findings.append(_finding("throat width x height (bounding box)", [round(float(x1[middle] - x0[middle]), 1), round(float(z1[middle] - z0[middle]), 1)], small["diameter"]))
    if circle_at is not None:
        offset = [round(float((x0[middle] + x1[middle]) / 2 - (x0[circle_at] + x1[circle_at]) / 2), 1),
                  round(float((z0[middle] + z1[middle]) / 2 - (z0[circle_at] + z1[circle_at]) / 2), 1)]
        findings.append(_finding("small circle centre minus big circle centre (x, z)", offset, small["centre"]))
    back = next((i for i in range(throat_index, len(us)) if area[i] >= 0.9 * straight_area), None)
    if back is not None:
        rising = next(i for i in range(int(np.searchsorted(us, run[1])), back + 1) if area[i] >= 1.2 * throat_area)
        findings.append(_finding("step back: area from 1.2 x throat to 0.9 x straight", [float(us[rising]), float(us[back])], None,
                                 note="an abrupt expansion, about this many mm long"))
    after = us >= (us[back] if back is not None else first_change)
    window_rows = max(3, int(BUMP_WINDOW_MM / step_mm) | 1)
    bumps = {}
    for label, values, sign in (("+x", x1, 1), ("-x", x0, -1)):
        usual = median_filter(np.where(area > 0, values, np.nan), size=window_rows, mode="nearest")
        flags = (sign * (values - usual) > BUMP_MM) & (area > 0)
        bumps[label] = [{"u_from": a, "u_to": b, "max_extra_mm": round(float(np.max((sign * (values - usual))[(us >= a) & (us <= b)])), 1)}
                        for a, b in _runs(flags, us, step_mm, MIN_RUN_MM)]
    messy = [{"u_from": a, "u_to": b} for a, b in _runs((pieces >= MESSY_PIECES) & (area > 0), us, step_mm, MIN_RUN_MM, join=40.0)]
    return {"findings": findings, "bumps": bumps, "messy_zones": messy, "straight_area_mm2": round(straight_area, 0),
            "throat_index_u": float(us[throat_index]), "after_throat_from": float(us[0] if not after.any() else us[after][0])}


def top_plate_findings(scan: Scan, spec: dict, bin_mm: float = 10.0) -> list:
    """The grille slot and the person hole, read from the top plate (surfaces near the top, seen in plan).

    The slot is the band across the width with (nearly) no surface. A hole shows as a smooth dome the scan puts over the gap:
    the biggest connected part of the plate that stands more than DOME_MM above it, near the access opening in the yaml."""
    geometry, start_y = scan.geometry, spec["start_scan_y"]
    centre_x, centre_z = spec["axis_scan_xz"]
    top = centre_z + spec["size"] / 2
    faces = geometry.faces
    centroid = geometry.vertices[faces].mean(axis=1)
    u = centroid[:, 1] - start_y
    band = (centroid[:, 2] > top - TOP_BAND_MM) & (np.abs(geometry.face_normals[:, 2]) > 0.7) & (u >= 0) & (u <= spec["length"])
    if band.sum() < 50:
        return [_finding("top plate", None, None, note="the scan has too little surface near the top to read the slot or the hole")]
    plate = trimesh.Trimesh(geometry.vertices, faces[band], process=False)
    points, _ = trimesh.sample.sample_surface(plate, TOP_SAMPLES, seed=0)
    along = points[:, 1] - start_y
    across = np.abs(points[:, 0] - centre_x) < 0.4 * spec["size"]
    edges = np.arange(0.0, spec["length"] + bin_mm, bin_mm)
    counts = np.histogram(along[across], bins=edges)[0]
    spans = [(a, b) for a, b in square_spans(spec)]
    in_span = np.array([any(a <= e < b for a, b in spans) for e in edges[:-1]])
    usual = float(np.median(counts[in_span & (counts > 0)])) if (in_span & (counts > 0)).any() else 0.0
    findings = []
    if spec["slot"] and usual:
        empty = (counts < EMPTY_SHARE * usual) & in_span
        runs = [r for r in _runs(empty, edges[:-1], bin_mm, MIN_RUN_MM) if r[1] + bin_mm > spec["slot"]["u_from"] - 300 and r[0] < spec["slot"]["u_from"] + spec["slot"]["length"] + 300]
        slot = spec["slot"]
        if runs:
            low, high = runs[0][0], runs[0][1] + bin_mm
            findings.append(_finding("slot across the top plate, from (empty of surface)", low, slot["u_from"]))
            findings.append(_finding("slot across the top plate, to", high, slot["u_from"] + slot["length"], note="the scan loses the slot's edges, so the empty band reads shorter than the slot"))
            findings.append(_finding("slot across the top plate, centre", (low + high) / 2, slot["u_from"] + slot["length"] / 2))
        else:
            findings.append(_finding("slot across the top plate", None, slot["u_from"], note="no empty band found"))
    access = spec["access"]
    if access and access["shape"] == "circle":
        plate_z = float(np.median(centroid[band & (u > 600), 2]))
        raised = np.flatnonzero((centroid[:, 2] > plate_z + DOME_MM) & (np.abs(u - access["u_centre"]) < 600) & (u >= 0))
        if len(raised) > 20:
            sub = trimesh.Trimesh(geometry.vertices, faces[raised], process=False)
            parts = trimesh.graph.connected_components(sub.face_adjacency, nodes=np.arange(len(raised)), min_len=10)
            if parts:
                biggest = max(parts, key=lambda part: sub.area_faces[part].sum())
                cut = centroid[raised[biggest]]
                us, xs = cut[:, 1] - start_y, cut[:, 0]
                u_low, u_high = np.percentile(us, [5, 95])
                x_low, x_high = np.percentile(xs, [5, 95])
                findings.append(_finding("dome over the access hole: centre u", round(float((u_low + u_high) / 2), 1), access["u_centre"]))
                findings.append(_finding("dome over the access hole: length along the tunnel", round(float(u_high - u_low), 1), access["diameter"],
                                         note="from the 5th to the 95th percentile; the dome is smooth, its rough ends reach further"))
                findings.append(_finding("dome over the access hole: width across", round(float(x_high - x_low), 1), access["diameter"]))
                findings.append(_finding("dome over the access hole: centre x from the centre line", round(float((x_low + x_high) / 2 - centre_x), 1), access["across_centre"]))
                findings.append(_finding("dome over the access hole: height above the plate", round(float(cut[:, 2].max() - plate_z), 1), None))
            else:
                findings.append(_finding("dome over the access hole", None, access["diameter"], note="no connected raised part found"))
        else:
            findings.append(_finding("dome over the access hole", None, access["diameter"], note="no raised part found near the access hole"))
    return findings


def analyse(scan: Scan, spec: dict, step_mm: float = DEFAULT_STEP_MM) -> dict:
    """Cut the scan along the tunnel and read the findings."""
    if not step_mm >= 1:
        raise ScanError("step_mm must be at least 1")
    rows = profile(scan, spec["start_scan_y"], spec["length"], step_mm)
    if not any(r["area"] > 0 for r in rows):
        raise ScanError("the scan has no closed cross-section along the tunnel: check start_scan_y in tunnel.yaml")
    result = analyse_profile(rows, spec, step_mm)
    result["findings"] += top_plate_findings(scan, spec)
    result.update(scan=scan.name, step_mm=float(step_mm), start_scan_y=spec["start_scan_y"], profile=[{k: round(v, 1) for k, v in r.items()} for r in rows])
    return result


def format_findings(result: dict) -> str:
    lines = [f"scan {result['scan']}, every {result['step_mm']:g} mm, u = scan y - {result['start_scan_y']:g}", ""]
    for f in result["findings"]:
        diff = f" (difference {f['difference']:+g})" if "difference" in f else ""
        lines.append(f"{f['name']}: scan {f['scan']} | yaml {f['owner']}{diff}" + (f"  - {f['note']}" if f["note"] else ""))
    for side, runs in result["bumps"].items():
        lines.append(f"bumps on {side}: " + (", ".join(f"{r['u_from']:g} to {r['u_to']:g} (+{r['max_extra_mm']:g})" for r in runs) or "none"))
    lines.append("messy zones (torn scan): " + (", ".join(f"{z['u_from']:g} to {z['u_to']:g}" for z in result["messy_zones"]) or "none"))
    return "\n".join(lines)


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scan-dir", default=Path(__file__).parent / "scan", type=Path)
    parser.add_argument("--spec", default=DEFAULT_SPEC, type=Path)
    parser.add_argument("--out", default=Path(__file__).parent / "out" / "tunnel_analysis.json", type=Path)
    parser.add_argument("--step", default=DEFAULT_STEP_MM, type=float)
    args = parser.parse_args(argv)
    scan = load_scan(args.scan_dir)
    if scan is None:
        raise SystemExit(f"no scan file in {args.scan_dir}")
    result = analyse(scan, load_spec(args.spec), args.step)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result), encoding="utf-8")
    print(format_findings(result))
    print(f"written: {args.out}")


if __name__ == "__main__":
    main()
