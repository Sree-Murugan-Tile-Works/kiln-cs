"""Fixtures for Scan Studio: a live server on a free port and a real Chrome via Playwright.

Browser tests are skipped when Playwright or Chrome is not available. The owner's real scan never enters the tests:
they build their own hollow box duct."""
import threading

import numpy as np
import pytest
import trimesh
from werkzeug.serving import make_server

from scan_studio.server import create_app

SOFTWARE_GL = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"]  # WebGL without a GPU


def hollow_box() -> trimesh.Trimesh:
    """Outer 2.0 x 0.5 x 0.3 m in glTF axes (Y up): in model mm it is 2000 long in X, 300 wide in Y, 500 high in Z.
    The hole is 1.9 x 0.4 x 0.2 m (the inner faces point into it, so a cut reads as a wall around a hole)."""
    outer = trimesh.creation.box(extents=(2.0, 0.5, 0.3))
    inner = trimesh.creation.box(extents=(1.9, 0.4, 0.2))
    inner.invert()
    return trimesh.util.concatenate([outer, inner])


def write_scan(folder, yaml_text=None, mesh=None, name="duct.glb"):
    folder.mkdir(parents=True, exist_ok=True)
    (mesh or hollow_box()).export(str(folder / name))
    if yaml_text is not None:
        (folder / "scan.yaml").write_text(yaml_text, encoding="utf-8")
    return folder


@pytest.fixture
def scan_dir(tmp_path):
    return write_scan(tmp_path / "scan_files")


def serve(app):
    """Run the app on a free port in a thread; returns the server (call .shutdown() when done)."""
    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    app.config["BASE_URL"] = f"http://127.0.0.1:{server.server_port}"
    return server


@pytest.fixture(scope="session")
def browser():
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as playwright:
        try:
            instance = playwright.chromium.launch(channel="chrome", args=SOFTWARE_GL)
        except Exception as exc:  # no Chrome installed
            pytest.skip(f"Chrome not available: {exc}")
        yield instance
        instance.close()


def open_page(browser, app):
    """Open a new page on the app and wait until the scan is shown; returns (context, page, errors)."""
    context = browser.new_context(viewport={"width": 1400, "height": 900})
    pg = context.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    pg.goto(app.config["BASE_URL"] + "/")
    pg.wait_for_selector("body[data-ready='1']", timeout=30000)
    return context, pg, errors
