"""Flask app for Duct Studio. Run with `python -m duct_studio` (http://127.0.0.1:5003)."""
from __future__ import annotations

from pathlib import Path

from flask import Flask, Response, jsonify, request, send_from_directory

from .annotations import (ANNOTATIONS_FILE, AnnotationError, load_annotations, save_annotations,
                          validate_annotations)
from .chat import ChatError, append_message, read_messages
from .events import sse_stream
from .fusion_export import generate_script
from .geometry import build_model, dimension_table
from .history import content_hash, list_snapshots, restore, snapshot_if_changed
from .mesh_export import to_obj
from .sketches import SKETCHES_FILE, SketchError, load_sketches, save_sketches, validate_sketches
from .spec import SpecError, load_spec

EVENT_POLL_SECONDS = 0.5

PACKAGE_DIR = Path(__file__).resolve().parent
DEFAULT_MODEL_DIR = PACKAGE_DIR / "model"
DEFAULT_STATE_DIR = PACKAGE_DIR / "state"
SPEC_FILE = "duct.yaml"
SHARED_DIR = PACKAGE_DIR.parent / "scan_studio" / "static" / "js"
SHARED_SCRIPTS = ("tunnel_model.js",)


def create_app(model_dir: Path | str = DEFAULT_MODEL_DIR, state_dir: Path | str = DEFAULT_STATE_DIR) -> Flask:
    """Build the app. `model_dir` holds the spec and saved sketches; `state_dir` holds chat and screenshots."""
    app = Flask(__name__, static_folder=str(PACKAGE_DIR / "static"), static_url_path="/static")
    app.config["MODEL_DIR"] = Path(model_dir)
    app.config["STATE_DIR"] = Path(state_dir)
    app.config["STATE_DIR"].mkdir(parents=True, exist_ok=True)

    def history_dir() -> Path:
        return app.config["STATE_DIR"] / "history"

    def file_version(name: str) -> str:
        path = app.config["MODEL_DIR"] / name
        return content_hash(path.read_text(encoding="utf-8")) if path.exists() else ""

    snapshot_if_changed(app.config["MODEL_DIR"] / SPEC_FILE, history_dir())

    def spec_path() -> Path:
        return app.config["MODEL_DIR"] / SPEC_FILE

    @app.get("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    @app.get("/shared/<name>")
    def shared_script(name):
        """Scripts that belong to another tool but draw something Duct Studio shows (the metal tunnel from Scan Studio)."""
        if name not in SHARED_SCRIPTS:
            return jsonify({"error": f"no shared script {name!r}"}), 404
        return send_from_directory(SHARED_DIR, name, mimetype="text/javascript")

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

    @app.get("/api/annotations")
    def api_annotations_get():
        try:
            return jsonify({"annotations": load_annotations(app.config["MODEL_DIR"] / ANNOTATIONS_FILE)})
        except AnnotationError as exc:
            return jsonify({"error": str(exc)}), 422

    @app.put("/api/annotations")
    def api_annotations_put():
        try:
            annotations = validate_annotations(request.get_json(silent=True))
        except AnnotationError as exc:
            return jsonify({"error": str(exc)}), 400
        save_annotations(app.config["MODEL_DIR"] / ANNOTATIONS_FILE, annotations)
        return jsonify({"annotations": annotations})

    @app.get("/api/export/fusion")
    def api_export_fusion():
        """A Fusion 360 script that rebuilds the model from its dimensions."""
        try:
            script = generate_script(load_spec(spec_path()), load_sketches(app.config["MODEL_DIR"] / SKETCHES_FILE))
        except (SpecError, SketchError, ValueError) as exc:
            return jsonify({"error": str(exc)}), 422
        return Response(script, mimetype="text/x-python",
                        headers={"Content-Disposition": "attachment; filename=duct_fusion360.py"})

    @app.get("/api/export/mesh.obj")
    def api_export_obj():
        try:
            obj = to_obj(build_model(load_spec(spec_path())))
        except SpecError as exc:
            return jsonify({"error": str(exc)}), 422
        return Response(obj, mimetype="text/plain", headers={"Content-Disposition": "attachment; filename=duct.obj"})

    @app.get("/api/events")
    def api_events():
        """Stream `model` and `sketches` events when those files change on disk."""
        def versions():
            return {"model": file_version(SPEC_FILE), "sketches": file_version(SKETCHES_FILE),
                    "annotations": file_version(ANNOTATIONS_FILE)}

        def on_change(name):
            if name != "model":
                return {}
            entry = snapshot_if_changed(spec_path(), history_dir())
            return {"summary": entry["summary"]} if entry else {"summary": []}

        stream = sse_stream(versions, on_change, poll=app.config.get("EVENT_POLL", EVENT_POLL_SECONDS))
        return Response(stream, mimetype="text/event-stream",
                        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/history")
    def api_history():
        snapshot_if_changed(spec_path(), history_dir())
        return jsonify({"snapshots": list_snapshots(history_dir())})

    @app.post("/api/history/restore")
    def api_history_restore():
        body = request.get_json(silent=True) or {}
        try:
            restore(spec_path(), history_dir(), body.get("name"))
        except SpecError as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify({"restored": body["name"]})

    return app
