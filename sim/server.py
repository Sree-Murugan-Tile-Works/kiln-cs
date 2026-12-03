"""
Web GUI backend for the kiln simulation.

A background thread steps the closed loop (``sim.loop.ClosedLoop``) faster than real time and keeps
a rolling history. The browser only draws: sliders are built from the parameter registry, every
change is validated here, and all numbers come from the simulation.

A second page, ``/kiln``, shows the whole-kiln model (stage 2) from its own runner
(``sim.kiln_runner.KilnRunner``) with its own ``/api/kiln/...`` routes.

Run:  python -m sim.server            (from the repo root, venv active)
Then open http://127.0.0.1:5002 (exhaust path) or http://127.0.0.1:5002/kiln (whole kiln)
"""
import argparse
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

from sim.kiln_runner import KilnRunner
from sim.runner import (SimRunner, HISTORY_SCANS, WALL_TICK_S, MAX_SCANS_PER_TICK, SPEEDS,   # noqa: F401 (re-exported)
                        DEFAULT_SPEED)
from sim.web_api import SimApi

DEFAULT_PORT = 5002
STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app(autostart: bool = True) -> Flask:
    app = Flask(__name__, static_folder=None)
    runner = SimRunner(autostart=autostart)
    app.config["RUNNER"] = runner

    kiln = KilnRunner(autostart=autostart)
    app.config["KILN_RUNNER"] = kiln
    api = SimApi(runner, kiln)           # all /api/... logic lives in sim/web_api.py, shared with the browser build
    app.config["API"] = api

    @app.get("/")
    def index():
        return send_from_directory(STATIC_DIR, "index.html")

    @app.get("/static/<path:name>")
    def static_files(name):
        return send_from_directory(STATIC_DIR, name)

    @app.get("/about")
    def about_page():
        return send_from_directory(STATIC_DIR, "about.html")

    @app.get("/kiln")
    def kiln_page():
        return send_from_directory(STATIC_DIR, "kiln.html")

    @app.route("/api/<path:rest>", methods=["GET", "POST"])
    def api_route(rest):
        status, payload = api.handle(request.method, f"/api/{rest}", request.get_json(silent=True), request.args)
        return jsonify(payload), status

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="Kiln process simulation GUI")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args()
    app = create_app()
    print(f"Kiln simulation GUI on http://{args.host}:{args.port}  (Ctrl+C to stop)")
    app.run(host=args.host, port=args.port, threaded=True, debug=False)


if __name__ == "__main__":
    main()
