"""The side menu shared by every page: each page loads it and every menu entry is a real page."""
import re
from pathlib import Path

import pytest

from sim.server import create_app, STATIC_DIR

NAV_JS = (Path(STATIC_DIR) / "nav.js").read_text(encoding="utf-8")


@pytest.fixture()
def client():
    app = create_app(autostart=False)
    yield app.test_client()
    app.config["RUNNER"].stop()
    app.config["KILN_RUNNER"].stop()


def _menu_paths() -> list[str]:
    return re.findall(r'\{ path: "([^"]+)"', NAV_JS)


def test_menu_lists_the_main_page_first():
    paths = _menu_paths()
    assert paths[0] == "/" and "/kiln" in paths


def test_every_menu_entry_is_a_served_page(client):
    for path in _menu_paths():
        assert client.get(path).status_code == 200, path


@pytest.mark.parametrize("path", ["/", "/kiln"])
def test_each_page_loads_the_menu(client, path):
    page = client.get(path).data
    assert b'id="sitenav"' in page and b"/static/nav.js" in page
    assert page.count(b'<div class="site-shell">') == 1
    assert page.count(b"<div") == page.count(b"</div>")        # the wrapper added around the page is closed


def test_menu_script_is_served(client):
    assert client.get("/static/nav.js").status_code == 200
