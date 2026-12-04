"""Tests for tools/fetch_weather.py. No network: the API is replaced by a fake fetcher."""

from __future__ import annotations

import importlib.util
import sqlite3
import urllib.error
import urllib.parse
from datetime import date
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "fetch_weather", Path(__file__).resolve().parents[2] / "tools" / "fetch_weather.py"
)
fw = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(fw)


def make_payload(times, **overrides):
    """A response with one value per variable per hour, overridable per variable."""
    hourly = {"time": times}
    for index, name in enumerate(fw.VARIABLES):
        hourly[name] = [float(index)] * len(times)
    hourly.update(overrides)
    return {"hourly": hourly}


# ---------------------------------------------------------------- year_chunks

def test_year_chunks_splits_at_year_boundaries():
    chunks = list(fw.year_chunks(date(2020, 6, 1), date(2022, 3, 15)))
    assert chunks == [
        (date(2020, 6, 1), date(2020, 12, 31)),
        (date(2021, 1, 1), date(2021, 12, 31)),
        (date(2022, 1, 1), date(2022, 3, 15)),
    ]


def test_year_chunks_single_day():
    assert list(fw.year_chunks(date(2024, 2, 29), date(2024, 2, 29))) == [
        (date(2024, 2, 29), date(2024, 2, 29))
    ]


def test_year_chunks_end_before_start_raises():
    with pytest.raises(ValueError):
        list(fw.year_chunks(date(2021, 1, 2), date(2021, 1, 1)))


# ------------------------------------------------------------------ build_url

def test_build_url_contains_expected_parameters():
    url = fw.build_url(8.93, 77.38, date(2020, 1, 1), date(2020, 12, 31), "era5_land")
    query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    assert query["latitude"] == ["8.93"]
    assert query["longitude"] == ["77.38"]
    assert query["start_date"] == ["2020-01-01"]
    assert query["end_date"] == ["2020-12-31"]
    assert query["models"] == ["era5_land"]
    assert query["timezone"] == ["Asia/Kolkata"]
    assert query["wind_speed_unit"] == ["ms"]
    assert query["hourly"] == [",".join(fw.VARIABLES)]


def test_build_url_rejects_unknown_model():
    with pytest.raises(ValueError):
        fw.build_url(8.93, 77.38, date(2020, 1, 1), date(2020, 1, 2), "gfs")


# ----------------------------------------------------------------- parse_rows

def test_parse_rows_shape_and_values():
    rows = fw.parse_rows(make_payload(["2020-01-01T00:00", "2020-01-01T01:00"]), "era5")
    assert len(rows) == 2
    assert rows[0][:2] == ("2020-01-01T00:00", "era5")
    assert len(rows[0]) == 2 + len(fw.VARIABLES)
    assert rows[0][2] == 0.0  # temperature_2m is the first variable


def test_parse_rows_drops_hours_where_everything_is_null():
    payload = make_payload(["2020-01-01T00:00", "2020-01-01T01:00"])
    for name in fw.VARIABLES:
        payload["hourly"][name][1] = None
    rows = fw.parse_rows(payload, "era5")
    assert [row[0] for row in rows] == ["2020-01-01T00:00"]


def test_parse_rows_missing_variable_becomes_null():
    payload = make_payload(["2020-01-01T00:00"])
    del payload["hourly"]["cloud_cover"]
    row = fw.parse_rows(payload, "era5_land")[0]
    assert row[2 + fw.VARIABLES.index("cloud_cover")] is None
    assert row[2 + fw.VARIABLES.index("temperature_2m")] == 0.0


def test_parse_rows_keeps_partially_null_hour():
    payload = make_payload(["2020-01-01T00:00"], wind_gusts_10m=[None])
    row = fw.parse_rows(payload, "era5")[0]
    assert row[2 + fw.VARIABLES.index("wind_gusts_10m")] is None


@pytest.mark.parametrize("payload", [{}, {"hourly": {}}, {"error": True, "reason": "bad"}])
def test_parse_rows_rejects_response_without_hourly_data(payload):
    with pytest.raises(ValueError):
        fw.parse_rows(payload, "era5")


def test_parse_rows_rejects_length_mismatch():
    payload = make_payload(["2020-01-01T00:00", "2020-01-01T01:00"], temperature_2m=[1.0])
    with pytest.raises(ValueError):
        fw.parse_rows(payload, "era5")


# ------------------------------------------------------------- save / download

@pytest.fixture
def conn():
    connection = sqlite3.connect(":memory:")
    yield connection
    connection.close()


def test_save_rows_ignores_duplicates(conn):
    fw.create_table(conn)
    rows = fw.parse_rows(make_payload(["2020-01-01T00:00"]), "era5")
    assert fw.save_rows(conn, rows) == 1
    assert fw.save_rows(conn, rows) == 0
    assert conn.execute("SELECT COUNT(*) FROM weather_hourly").fetchone()[0] == 1


def test_save_rows_keeps_existing_values(conn):
    fw.create_table(conn)
    fw.save_rows(conn, fw.parse_rows(make_payload(["2020-01-01T00:00"]), "era5"))
    changed = make_payload(["2020-01-01T00:00"], temperature_2m=[99.0])
    fw.save_rows(conn, fw.parse_rows(changed, "era5"))
    stored = conn.execute("SELECT temperature_2m FROM weather_hourly").fetchone()[0]
    assert stored == 0.0


def test_same_hour_is_stored_once_per_model(conn):
    fw.create_table(conn)
    rows = fw.parse_rows(make_payload(["2020-01-01T00:00"]), "era5")
    rows += fw.parse_rows(make_payload(["2020-01-01T00:00"]), "era5_land")
    assert fw.save_rows(conn, rows) == 2


def test_download_requests_every_model_and_year(conn):
    requested = []

    def fake_fetch(url):
        query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        requested.append((query["models"][0], query["start_date"][0], query["end_date"][0]))
        return make_payload([f"{query['start_date'][0]}T00:00"])

    added = fw.download(
        conn, 8.93, 77.38, date(2020, 1, 1), date(2021, 6, 30), fetch=fake_fetch, pause=0
    )
    assert requested == [
        ("era5", "2020-01-01", "2020-12-31"),
        ("era5", "2021-01-01", "2021-06-30"),
        ("era5_land", "2020-01-01", "2020-12-31"),
        ("era5_land", "2021-01-01", "2021-06-30"),
    ]
    assert added == {"era5": 2, "era5_land": 2}


def test_download_second_run_adds_nothing(conn):
    def fake_fetch(url):
        return make_payload(["2020-01-01T00:00"])

    fw.download(conn, 8.93, 77.38, date(2020, 1, 1), date(2020, 1, 2), fetch=fake_fetch, pause=0)
    again = fw.download(
        conn, 8.93, 77.38, date(2020, 1, 1), date(2020, 1, 2), fetch=fake_fetch, pause=0
    )
    assert again == {"era5": 0, "era5_land": 0}


# ----------------------------------------------------------------- fetch_json

class _FakeResponse:
    def __init__(self, body: bytes):
        self._body = body

    def read(self, *_):
        data, self._body = self._body, b""
        return data

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def _http_error(code):
    return urllib.error.HTTPError("http://x", code, "err", {}, _FakeResponse(b'{"reason":"r"}'))


def test_fetch_json_retries_on_rate_limit(monkeypatch):
    monkeypatch.setattr(fw.time, "sleep", lambda _s: None)
    calls = []

    def fake_urlopen(url, timeout):
        calls.append(url)
        if len(calls) == 1:
            raise _http_error(429)
        return _FakeResponse(b'{"ok": 1}')

    monkeypatch.setattr(fw.urllib.request, "urlopen", fake_urlopen)
    assert fw.fetch_json("http://x") == {"ok": 1}
    assert len(calls) == 2


def test_fetch_json_does_not_retry_bad_request(monkeypatch):
    monkeypatch.setattr(fw.time, "sleep", lambda _s: None)
    calls = []

    def fake_urlopen(url, timeout):
        calls.append(url)
        raise _http_error(400)

    monkeypatch.setattr(fw.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(RuntimeError, match="400"):
        fw.fetch_json("http://x")
    assert len(calls) == 1


def test_fetch_json_gives_up_after_max_attempts(monkeypatch):
    monkeypatch.setattr(fw.time, "sleep", lambda _s: None)
    calls = []

    def fake_urlopen(url, timeout):
        calls.append(url)
        raise urllib.error.URLError("down")

    monkeypatch.setattr(fw.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(RuntimeError, match="Could not reach"):
        fw.fetch_json("http://x")
    assert len(calls) == fw.MAX_ATTEMPTS
