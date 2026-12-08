"""Flask app for Scan Studio. Run with `python -m scan_studio` (http://127.0.0.1:5004).

The server does all the geometry; the page only draws it. Every route works on the one scan in `scan_dir`.
"""
from __future__ import annotations

import json
from pathlib import Path

from flask import Flask, Response, jsonify, request, send_from_directory

from .analyse import DEFAULT_STEP_MM as ANALYSE_STEP_MM, analyse, format_findings
from .extract import DEFAULT_STEP_MM, extract_model
from .pointcloud import CLOUD_FORMATS, MAX_POINTS, cloud_bytes, sample_points
from .scan import (TAP_NAMES, ScanError, check_taps, info as scan_info, load_scan, load_taps, move_scan, report_csv,
                   save_taps, section, set_placement, set_wall, taps_report, to_glb, version as scan_version)
from .tunnel import DEFAULT_SPEC, build_tunnel, load_spec

PACKAGE_DIR = Path(__file__).resolve().parent
DEFAULT_SCAN_DIR = PACKAGE_DIR / "scan"
DEFAULT_OUT_DIR = PACKAGE_DIR / "out"
DEFAULT_CLOUD_POINTS = 200_000
MODEL_FILE = "scan_model.json"
ANALYSIS_FILE = "tunnel_analysis.json"


def create_app(scan_dir: Path | str = DEFAULT_SCAN_DIR, out_dir: Path | str = DEFAULT_OUT_DIR,
               tunnel_spec: Path | str = DEFAULT_SPEC) -> Flask:
    """`scan_dir` holds the mesh file, scan.yaml and taps.yaml; `out_dir` receives the extracted model and the analysis;
    `tunnel_spec` is the clean tunnel's yaml (`model/tunnel.yaml`)."""
    app = Flask(__name__, static_folder=str(PACKAGE_DIR / "static"), static_url_path="/static")
    app.config["SCAN_DIR"] = Path(scan_dir)
    app.config["OUT_DIR"] = Path(out_dir)
    app.config["TUNNEL_SPEC"] = Path(tunnel_spec)

    @app.errorhandler(ScanError)
    def scan_error(exc):
        return jsonify({"error": str(exc)}), 400

    def current_scan():
        scan = load_scan(app.config["SCAN_DIR"])
        if scan is None:
            raise ScanError("no scan file in the scan folder")
        return scan

    def info_now():
        scan = load_scan(app.config["SCAN_DIR"])
        return scan_info(scan, load_taps(app.config["SCAN_DIR"]) if scan else None)

    def body() -> dict:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ScanError("send a JSON object")
        return data

    def axis_arg():
        return request.args.get("axis", "y")

    def wall_arg():
        return request.args.get("wall", type=float)

    @app.get("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    @app.get("/favicon.ico")
    def favicon():
        return "", 204

    @app.get("/api/scan")
    def api_info():
        """Size, placement and markers of the scan, or {"available": false} when there is no mesh file."""
        try:
            return jsonify(info_now())
        except ScanError as exc:
            return jsonify({"available": False, "error": str(exc)}), 422

    @app.get("/api/scan/mesh.glb")
    def api_mesh():
        """The scan as a GLB (model axes, Z up, metres, not placed: the page applies the placement)."""
        scan = current_scan()
        response = Response(to_glb(scan), mimetype="model/gltf-binary")
        response.set_etag(scan_version(scan))
        return response.make_conditional(request)

    @app.get("/api/scan/points.<fmt>")
    def api_points(fmt):
        """Sampled surface points of the placed scan as ply / las / pts / xyz, in model millimetres."""
        if fmt not in CLOUD_FORMATS:
            return jsonify({"error": f"format must be one of {list(CLOUD_FORMATS)}"}), 404
        scan = current_scan()
        count = request.args.get("n", DEFAULT_CLOUD_POINTS, type=int)
        if not 1 <= count <= MAX_POINTS:
            return jsonify({"error": f"n must be between 1 and {MAX_POINTS}"}), 400
        points, _normals, colors = sample_points(scan.meshes, count, request.args.get("seed", 0, type=int))
        headers = {"Content-Disposition": f"attachment; filename={scan.name}_cloud.{fmt}"} if request.args.get("download") else {}
        return Response(cloud_bytes(fmt, points, colors), mimetype="application/octet-stream", headers=headers)

    @app.get("/api/scan/section")
    def api_section():
        """One cut at `axis` (x, y or z) = `at` millimetres: area, outlines, open gaps."""
        at = request.args.get("at", type=float)
        if at is None:
            raise ScanError("give the position as ?at=<mm>")
        return jsonify(section(current_scan(), request.args.get("axis", "x"), at))

    @app.post("/api/scan/move")
    def api_move():
        """Move the scan: {"shift_mm": [dx, dy, dz], "turn_deg": r}. Turns about the vertical through its centre."""
        data = body()
        move_scan(app.config["SCAN_DIR"], data.get("shift_mm", [0, 0, 0]), data.get("turn_deg", 0))
        return jsonify(info_now())

    @app.post("/api/scan/placement")
    def api_placement():
        """Set the placement outright: {"offset_mm": [x, y, z], "rotate_deg": r}."""
        data = body()
        set_placement(app.config["SCAN_DIR"], data.get("offset_mm", [0, 0, 0]), data.get("rotate_deg", 0))
        return jsonify(info_now())

    @app.post("/api/scan/wall")
    def api_wall():
        """Set the wall thickness of the metal duct: {"wall_mm": 5}."""
        set_wall(app.config["SCAN_DIR"], body().get("wall_mm"))
        return jsonify(info_now())

    @app.get("/api/scan/taps")
    def api_taps():
        return jsonify(load_taps(app.config["SCAN_DIR"]))

    @app.put("/api/scan/taps")
    def api_taps_put():
        """Save the markers: {"p1": [x, y, z] | null, "p2": ...} (a name left out is cleared)."""
        return jsonify(save_taps(app.config["SCAN_DIR"], check_taps(body(), "taps")))

    @app.get("/api/scan/taps/report")
    def api_report():
        """Areas at both taps (outer, flow, equivalent diameter), their distance and area ratio."""
        return jsonify(taps_report(current_scan(), load_taps(app.config["SCAN_DIR"]), axis_arg(), wall_arg()))

    @app.get("/api/scan/taps/report.csv")
    def api_report_csv():
        report = taps_report(current_scan(), load_taps(app.config["SCAN_DIR"]), axis_arg(), wall_arg())
        return Response(report_csv(report), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=taps_report.csv"})

    @app.post("/api/scan/extract")
    def api_extract():
        """Extract the clean duct model (stations with fitted outlines) and save it as scan_model.json."""
        data = request.get_json(silent=True) or {}
        model = extract_model(current_scan(), app.config["SCAN_DIR"], data.get("axis", "y"),
                              data.get("step_mm", DEFAULT_STEP_MM), data.get("wall_mm"))
        app.config["OUT_DIR"].mkdir(parents=True, exist_ok=True)
        (app.config["OUT_DIR"] / MODEL_FILE).write_text(json.dumps(model), encoding="utf-8")
        return jsonify(model)

    @app.get("/api/scan/model.json")
    def api_model():
        path = app.config["OUT_DIR"] / MODEL_FILE
        if not path.exists():
            return jsonify({"error": "no model extracted yet: press Extract model"}), 404
        return Response(path.read_text(encoding="utf-8"), mimetype="application/json",
                        headers={"Content-Disposition": f"attachment; filename={MODEL_FILE}"} if request.args.get("download") else {})

    @app.get("/api/scan/tunnel.json")
    def api_tunnel():
        """The clean metal tunnel built from tunnel.yaml (tunnel frame, mm): shell, strips, attach points."""
        return jsonify(build_tunnel(load_spec(app.config["TUNNEL_SPEC"])))

    @app.post("/api/scan/tunnel/analyse")
    def api_tunnel_analyse():
        """Cut the scan along the tunnel and compare what it shows with tunnel.yaml; saved as tunnel_analysis.json."""
        data = request.get_json(silent=True) or {}
        result = analyse(current_scan(), load_spec(app.config["TUNNEL_SPEC"]), data.get("step_mm", ANALYSE_STEP_MM))
        result["text"] = format_findings(result)
        app.config["OUT_DIR"].mkdir(parents=True, exist_ok=True)
        (app.config["OUT_DIR"] / ANALYSIS_FILE).write_text(json.dumps(result), encoding="utf-8")
        return jsonify(result)

    @app.get("/api/scan/tunnel/analysis.json")
    def api_tunnel_analysis():
        path = app.config["OUT_DIR"] / ANALYSIS_FILE
        if not path.exists():
            return jsonify({"error": "no analysis yet: press Analyse against the scan"}), 404
        return Response(path.read_text(encoding="utf-8"), mimetype="application/json")

    return app
