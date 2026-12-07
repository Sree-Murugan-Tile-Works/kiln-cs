"""Fixtures: a live server on a free port with a copy of the model, and a real Chrome via Playwright.

Browser tests are skipped when Playwright or Chrome is not available."""
import io
import shutil
import threading

import pytest
from werkzeug.serving import make_server

from duct_studio.server import DEFAULT_MODEL_DIR, create_app

SOFTWARE_GL = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"]  # WebGL without a GPU


@pytest.fixture
def app(tmp_path):
    model_dir = tmp_path / "model"
    shutil.copytree(DEFAULT_MODEL_DIR, model_dir)
    return create_app(model_dir=model_dir, state_dir=tmp_path / "state")


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def live_server(app):
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    app.config["EVENT_POLL"] = 0.1                       # fast change detection for tests
    app.config["BASE_URL"] = f"http://127.0.0.1:{server.server_port}"
    yield app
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


@pytest.fixture
def page(browser, live_server):
    """A loaded Duct Studio page. Fails the test if the page logged a JavaScript error."""
    context = browser.new_context(viewport={"width": 1500, "height": 900})
    pg = context.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    pg.goto(live_server.config["BASE_URL"] + "/")
    pg.wait_for_selector("body[data-ready=yes]", timeout=20000)
    pg.duct_errors = errors
    yield pg
    context.close()
    assert not errors, f"JavaScript errors: {errors}"


def count_colours(pg, selector, background=(20, 24, 29)):
    """Number of pixels in an element that differ from the flat background: 0 means a blank view."""
    from PIL import Image
    image = Image.open(io.BytesIO(pg.locator(selector).screenshot())).convert("RGB")
    return sum(1 for px in image.getdata() if max(abs(px[i] - background[i]) for i in range(3)) > 12)
