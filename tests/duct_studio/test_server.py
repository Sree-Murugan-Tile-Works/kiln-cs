"""Flask API and the static page."""
from duct_studio.server import SPEC_FILE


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
