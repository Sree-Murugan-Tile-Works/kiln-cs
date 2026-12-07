"""Flask app for Duct Studio. Run with `python -m duct_studio` (http://127.0.0.1:5003)."""
from __future__ import annotations

from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

from .chat import ChatError, append_message, read_messages
from .geometry import build_model, dimension_table
from .sketches import SKETCHES_FILE, SketchError, load_sketches, save_sketches, validate_sketches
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

    @app.get("/api/sketches")
    def api_sketches_get():
        try:
            return jsonify({"sketches": load_sketches(app.config["MODEL_DIR"] / SKETCHES_FILE)})
        except SketchError as exc:
            return jsonify({"error": str(exc)}), 422

    @app.put("/api/sketches")
    def api_sketches_put():
        """Replace all sketches. The browser sends the full list after every edit."""
        try:
            sketches = validate_sketches(request.get_json(silent=True))
        except SketchError as exc:
            return jsonify({"error": str(exc)}), 400
        save_sketches(app.config["MODEL_DIR"] / SKETCHES_FILE, sketches)
        return jsonify({"sketches": sketches})

    @app.get("/api/chat")
    def api_chat_get():
        after = request.args.get("after", 0, type=int)
        return jsonify({"messages": read_messages(app.config["STATE_DIR"], after)})

    @app.post("/api/chat")
    def api_chat_post():
        """A message from the browser: text plus optional selection, sketch, view and screenshot."""
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify({"error": "expected a JSON object"}), 400
        context = {k: body[k] for k in ("selection", "sketch", "view") if body.get(k) is not None}
        try:
            message = append_message(app.config["STATE_DIR"], "user", body.get("text"), context,
                                     screenshot=body.get("screenshot"))
        except ChatError as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify(message)

    @app.post("/api/chat/reply")
    def api_chat_reply():
        """A reply from Claude through HTTP (the command line tool writes the log directly)."""
        body = request.get_json(silent=True) or {}
        try:
            return jsonify(append_message(app.config["STATE_DIR"], "claude", body.get("text")))
        except ChatError as exc:
            return jsonify({"error": str(exc)}), 400

    return app
