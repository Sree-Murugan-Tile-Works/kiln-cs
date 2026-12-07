"""Fixtures: a live server on a free port with a copy of the model, and a real Chrome via Playwright.

Browser tests are skipped when Playwright or Chrome is not available."""
import io
import shutil
import threading

import pytest
from werkzeug.serving import make_server

from pathlib import Path

from duct_studio.server import DEFAULT_MODEL_DIR, SPEC_FILE, create_app

SOFTWARE_GL = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"]  # WebGL without a GPU


SAMPLE_SPEC = Path(__file__).parent / "data" / "sample_duct.yaml"   # a made-up kiln duct for the tests


EMPTY_SPEC = "name: Empty" + chr(10) + "units: mm" + chr(10) + "parts: []" + chr(10) + "centerline: []" + chr(10)   # the owner's model never enters the tests


def make_app(tmp_path, sample: bool):
    """An app on a fresh model folder holding either the test duct or an empty model."""
    model_dir = tmp_path / "model"
    model_dir.mkdir()
    if sample:
        shutil.copyfile(SAMPLE_SPEC, model_dir / SPEC_FILE)
    else:
        (model_dir / SPEC_FILE).write_text(EMPTY_SPEC, encoding="utf-8")
    return create_app(model_dir=model_dir, state_dir=tmp_path / "state", scan_dir=tmp_path / "scan")   # empty scan folder: the owner's real scan never enters the tests


@pytest.fixture
def app(tmp_path):
    return make_app(tmp_path, sample=True)


@pytest.fixture
def empty_app(tmp_path):
    return make_app(tmp_path, sample=False)


@pytest.fixture
def client(app):
    return app.test_client()


def serve(app):
    """Run the app on a free port in a thread; returns the server (call .shutdown() when done)."""
    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    app.config["EVENT_POLL"] = 0.1                       # fast change detection for tests
    app.config["BASE_URL"] = f"http://127.0.0.1:{server.server_port}"
    return server


@pytest.fixture
def live_server(app):
    server = serve(app)
    yield app
    server.shutdown()


@pytest.fixture
def empty_live_server(empty_app):
    server = serve(empty_app)
    yield empty_app
    server.shutdown()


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


def open_page(browser, server_app):
    """Open a new browser page on the app and wait until it is ready; returns (context, page, errors)."""
    context = browser.new_context(viewport={"width": 1500, "height": 900})
    # Panel sections start folded for a new user (layout.js); the tests drive every control, so open them all
    # unless a test stored its own layout.
    context.add_init_script("if (!localStorage.getItem('duct-studio-layout')) "
                            "localStorage.setItem('duct-studio-layout', JSON.stringify({folds: {'*': 'open'}}));")
    pg = context.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    pg.goto(server_app.config["BASE_URL"] + "/")
    pg.wait_for_selector("body[data-ready=yes]", timeout=20000)
    pg.duct_errors = errors
    return context, pg, errors


@pytest.fixture
def page(browser, live_server):
    """A loaded Duct Studio page on the sample duct. Fails the test if the page logged a JavaScript error."""
    context, pg, errors = open_page(browser, live_server)
    yield pg
    context.close()
    assert not errors, f"JavaScript errors: {errors}"


@pytest.fixture
def empty_page(browser, empty_live_server):
    """A loaded Duct Studio page on the shipped, empty model."""
    context, pg, errors = open_page(browser, empty_live_server)
    yield pg
    context.close()
    assert not errors, f"JavaScript errors: {errors}"


def count_colours(pg, selector, background=(20, 24, 29)):
    """Number of pixels in an element that differ from the flat background: 0 means a blank view."""
    from PIL import Image
    image = Image.open(io.BytesIO(pg.locator(selector).screenshot())).convert("RGB")
    return sum(1 for px in image.getdata() if max(abs(px[i] - background[i]) for i in range(3)) > 12)
