"""Snapshots, change summaries and the event stream."""
import copy
import json
from datetime import datetime, timedelta

import pytest
import yaml

from duct_studio.events import HEARTBEAT_SECONDS, sse_stream
from duct_studio.history import diff_specs, list_snapshots, restore, snapshot_if_changed
from duct_studio.server import SPEC_FILE
from duct_studio.spec import SpecError, load_spec

T0 = datetime(2026, 12, 7, 10, 0, 0)


def edit_spec(app, mutate):
    path = app.config["MODEL_DIR"] / SPEC_FILE
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    mutate(raw)
    path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")


def part(raw, pid):
    return next(p for p in raw["parts"] if p["id"] == pid)


def test_diff_describes_added_removed_and_changed_parts():
    old = {"parts": [{"id": "a", "length": 10, "wall": 2}, {"id": "b", "length": 5}]}
    new = {"parts": [{"id": "a", "length": 12, "od": 9}, {"id": "c", "kind": "round_tube", "material": "metal"}]}
    lines = diff_specs(old, new)
    assert "added part c (round_tube, metal)" in lines and "removed part b" in lines
    assert "a: length 10 -> 12" in lines and "a: wall 2 -> -" in lines and "a: od - -> 9" in lines
    assert diff_specs(old, old) == []
    assert diff_specs(None, new) == ["spec could not be compared (not valid YAML)"]


def test_diff_survives_a_broken_parts_entry():
    assert diff_specs({"parts": [{"id": "a"}]}, {"parts": 5}) == ["removed part a"]
    assert diff_specs({"parts": "x"}, {"parts": None}) == []


def test_diff_summary_is_capped():
    old = {"parts": [{"id": f"p{i}", "x": 1} for i in range(30)]}
    new = {"parts": [{"id": f"p{i}", "x": 2} for i in range(30)]}
    lines = diff_specs(old, new)
    assert len(lines) == 13 and lines[-1] == "..."


def test_snapshot_only_when_content_changes(tmp_path):
    spec, history = tmp_path / "duct.yaml", tmp_path / "h"
    assert snapshot_if_changed(tmp_path / "missing.yaml", history) is None
    spec.write_text("parts: [1]\n", encoding="utf-8")
    first = snapshot_if_changed(spec, history, T0)
    assert first["summary"] == ["first snapshot"] and first["ts"] == "2026-12-07 10:00:00"
    assert snapshot_if_changed(spec, history, T0 + timedelta(seconds=5)) is None
    spec.write_text("parts: [2]\n", encoding="utf-8")
    assert snapshot_if_changed(spec, history, T0 + timedelta(seconds=10)) is not None
    assert len(list(history.iterdir())) == 2


def test_list_is_newest_first_with_summaries(app):
    path, history = app.config["MODEL_DIR"] / SPEC_FILE, app.config["STATE_DIR"] / "history"
    edit_spec(app, lambda r: part(r, "chimney").update(length=40000))
    snapshot_if_changed(path, history, datetime.now() + timedelta(seconds=2))
    entries = list_snapshots(history)
    assert entries[0]["summary"] == ["chimney: length 38100 -> 40000"]
    assert entries[-1]["summary"] == ["first snapshot"]


def test_restore_brings_back_an_old_version_and_keeps_the_current_one(app):
    path, history = app.config["MODEL_DIR"] / SPEC_FILE, app.config["STATE_DIR"] / "history"
    original = path.read_text(encoding="utf-8")
    first = list_snapshots(history)[0]["name"]
    edit_spec(app, lambda r: part(r, "chimney").update(length=40000))
    restore(path, history, first)
    assert path.read_text(encoding="utf-8") == original
    assert load_spec(path).part("chimney").length == 38100
    texts = [(history / e["name"]).read_text(encoding="utf-8") for e in list_snapshots(history)]
    assert any("40000" in t for t in texts)        # the edited version survives as a snapshot


@pytest.mark.parametrize("name", ["../duct.yaml", "nope", "20261207-100000-0123456789.yaml", None])
def test_restore_rejects_unknown_names(app, name):
    with pytest.raises(SpecError):
        restore(app.config["MODEL_DIR"] / SPEC_FILE, app.config["STATE_DIR"] / "history", name)


def test_restore_refuses_an_invalid_snapshot(app):
    path, history = app.config["MODEL_DIR"] / SPEC_FILE, app.config["STATE_DIR"] / "history"
    path.write_text("parts: 5\n", encoding="utf-8")
    bad = snapshot_if_changed(path, history, datetime.now() + timedelta(seconds=3))["name"]
    with pytest.raises(SpecError):
        restore(path, history, bad)


def test_history_api(client, app):
    assert client.get("/api/history").get_json()["snapshots"][0]["summary"] == ["first snapshot"]
    first = client.get("/api/history").get_json()["snapshots"][0]["name"]
    edit_spec(app, lambda r: part(r, "flue").update(length=7000))
    snapshots = client.get("/api/history").get_json()["snapshots"]
    assert snapshots[0]["summary"] == ["flue: length 6000 -> 7000"]
    assert client.post("/api/history/restore", json={"name": first}).status_code == 200
    assert client.get("/api/model").get_json()["parts"][0]["length"] == 6000
    assert client.post("/api/history/restore", json={"name": "bad"}).status_code == 400


def test_stream_reports_changes_with_extra_data_and_heartbeats():
    versions = iter([{"model": "a", "sketches": "x"}, {"model": "a", "sketches": "x"},
                     {"model": "b", "sketches": "x"}, {"model": "b", "sketches": "y"}] + [{"model": "b", "sketches": "y"}] * 40)
    steps = {"n": 0}

    def stop():
        steps["n"] += 1
        return steps["n"] > 4 + HEARTBEAT_SECONDS * 2          # long enough for a heartbeat at poll=0.5

    out = list(sse_stream(lambda: next(versions), lambda name: {"summary": ["s"]} if name == "model" else {},
                          poll=0.5, sleep=lambda s: None, stop=stop))
    assert out[0].startswith("retry:")
    events = [chunk for chunk in out if chunk.startswith("event:")]
    assert events[0].startswith("event: model") and json.loads(events[0].split("data: ")[1]) == {"version": "b", "summary": ["s"]}
    assert events[1].startswith("event: sketches") and json.loads(events[1].split("data: ")[1]) == {"version": "y"}
    assert any(chunk.startswith(": keep-alive") for chunk in out)


def test_events_endpoint_streams_and_starts_with_retry(app):
    app.config["EVENT_POLL"] = 0.05
    with app.test_client() as client:
        response = client.get("/api/events", buffered=False)
        assert response.mimetype == "text/event-stream"
        assert next(iter(response.response)).decode().startswith("retry:")
        edit_spec(app, lambda r: part(r, "flue").update(length=6500))
        chunk = next(iter(response.response)).decode()
        assert chunk.startswith("event: model") and "flue: length 6000 -> 6500" in chunk
        response.close()
