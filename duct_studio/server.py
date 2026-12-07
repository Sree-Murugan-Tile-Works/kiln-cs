"""Flask app for Duct Studio. Run with `python -m duct_studio` (http://127.0.0.1:5003)."""
from __future__ import annotations

from pathlib import Path

from flask import Flask, jsonify, send_from_directory

from .geometry import build_model, dimension_table
from .spec import SpecError, load_spec

PACKAGE_DIR = Path(__file__).resolve().parent
DEFAULT_MODEL_DIR = PACKAGE_DIR / "model"
DEFAULT_STATE_DIR = PACKAGE_DIR / "state"
SPEC_FILE = "duct.yaml"


def create_app(model_dir: Path | str = DEFAULT_MODEL_DIR, state_dir: Path | str = DEFAULT_STATE_DIR) -> Flask:
    """Build the app. `model_dir` holds the spec and saved sketches; `state_dir` holds chat and screenshots."""
    app = Flask(__name__, static_folder=str(PACKAGE_DIR / "static"), static_url_path="/static")
    app.config["MODEL_DIR"] = Path(model_dir)
    app.config["STATE_DIR"] = Path(state_dir)
    app.config["STATE_DIR"].mkdir(parents=True, exist_ok=True)

    def spec_path() -> Path:
        return app.config["MODEL_DIR"] / SPEC_FILE

    @app.get("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    @app.get("/favicon.ico")
    def favicon():
        return "", 204

    @app.get("/api/model")
    def api_model():
        """The meshes and metadata for the viewer, or the spec error so the page can show it."""
        try:
            spec = load_spec(spec_path())
        except SpecError as exc:
            return jsonify({"error": str(exc)}), 422
        model = build_model(spec)
        model["dimension_table"] = dimension_table(spec)
        return jsonify(model)

    return app
