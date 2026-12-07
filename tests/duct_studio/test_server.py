"""Flask API and the static page."""
import shutil

import pytest

from duct_studio.server import DEFAULT_MODEL_DIR, SPEC_FILE, create_app


@pytest.fixture
def app(tmp_path):
    model_dir = tmp_path / "model"
    shutil.copytree(DEFAULT_MODEL_DIR, model_dir)
    return create_app(model_dir=model_dir, state_dir=tmp_path / "state")


@pytest.fixture
def client(app):
    return app.test_client()


def test_index_page_is_served(client):
    response = client.get("/")
    assert response.status_code == 200 and b"Duct Studio" in response.data


def test_model_endpoint_returns_parts_and_table(client):
    data = client.get("/api/model").get_json()
    assert data["name"] == "Kiln exhaust duct"
    assert [p["id"] for p in data["parts"]][0] == "flue"
    assert data["dimension_table"] and data["centerline"]
    assert set(data["materials"]) >= {"metal", "brick"}


def test_model_endpoint_reports_a_broken_spec_instead_of_crashing(app, client):
    (app.config["MODEL_DIR"] / SPEC_FILE).write_text("parts: []", encoding="utf-8")
    response = client.get("/api/model")
    assert response.status_code == 422 and "parts" in response.get_json()["error"]
