"""The temporary About and approval page: served, linked from the menu, has the review sections,
and carries nothing that should not be shown to other people."""
import re

import pytest

from sim.server import create_app


@pytest.fixture()
def client():
    app = create_app(autostart=False)
    yield app.test_client()
    app.config["RUNNER"].stop()
    app.config["KILN_RUNNER"].stop()


def test_about_page_is_served_and_in_the_menu(client):
    page = client.get("/about")
    assert page.status_code == 200
    assert b'path: "/about"' in client.get("/static/nav.js").data
    assert b'id="sitenav"' in page.data and page.data.count(b"<div") == page.data.count(b"</div>")


def test_about_page_has_the_review_sections(client):
    text = client.get("/about").data.decode("utf-8")
    for anchor in ("try", "architecture", "who", "failsafe", "decisions", "plan", "questions"):
        assert f'id="{anchor}"' in text, anchor
        assert f'href="#{anchor}"' in text, anchor           # the contents list reaches every section
    assert "The Pi never stops the fan" in text
    assert "temporary" in text.lower()


def test_status_badges_are_only_the_three_known_kinds(client):
    text = client.get("/about").data.decode("utf-8")
    kinds = set(re.findall(r'class="badge (\w+)', text))
    assert kinds == {"decided", "proposed", "open"}


def test_links_on_the_page_point_to_real_pages(client):
    text = client.get("/about").data.decode("utf-8")
    for path in set(re.findall(r'href="(/[^"#]*)"', text)):
        if path.startswith("/static/"):
            continue
        assert client.get(path).status_code == 200, path


def test_page_leaves_out_addresses_and_logins(client):
    text = client.get("/about").data.decode("utf-8").lower()
    assert not re.search(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", text)    # no IP addresses
    for word in ("password", "secrets.yaml", "ssh admin"):
        assert word not in text
