"""Stage 5 tests: the pusher against a local test HTTP server (no internet)."""

import json
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from gateway.config import PushConfig
from gateway.pusher import Pusher, build_payload
from gateway.store import Store

FIXED_NOW = datetime(2026, 12, 19, 14, 0, 0, tzinfo=timezone.utc)
POINTS = [1, 2, 3, 61]


@pytest.fixture
def store():
    s = Store()
    s.set(1, 292.0)
    s.set_error(2, "no reply")
    s.set(61, 20.5)
    return s


class FakeWebServer:
    """Records every request; answers with ``status``."""

    def __init__(self, status=200):
        self.status = status
        self.requests = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                outer.requests.append({"path": self.path, "headers": dict(self.headers),
                                       "body": json.loads(self.rfile.read(length))})
                self.send_response(outer.status)
                self.end_headers()

            def log_message(self, *args):
                pass

        self.httpd = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/api/firing/temperatures"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def web():
    server = FakeWebServer()
    yield server
    server.close()


def pusher(url, store, key="secret", timeout=2.0):
    return Pusher(PushConfig(url=url, api_key=key, interval_s=0.05, timeout_s=timeout), store, POINTS,
                  threading.Event(), now=lambda: FIXED_NOW)


def test_payload_lists_every_point_in_order_with_null_for_missing(store):
    payload = build_payload(store, POINTS, FIXED_NOW)
    assert payload["readings"] == [{"point": 1, "temp_c": 292.0}, {"point": 2, "temp_c": None},
                                   {"point": 3, "temp_c": None}, {"point": 61, "temp_c": 20.5}]
    assert datetime.fromisoformat(payload["scan_time"]) == FIXED_NOW
    json.dumps(payload)                                              # must be valid JSON (no NaN, no objects)


def test_push_sends_json_with_bearer_key(web, store):
    assert pusher(web.url, store).push_once() is True
    sent = web.requests[0]
    assert sent["path"] == "/api/firing/temperatures"
    assert sent["headers"]["Authorization"] == "Bearer secret"
    assert sent["headers"]["Content-Type"] == "application/json"
    assert sent["body"]["readings"][0] == {"point": 1, "temp_c": 292.0}


def test_no_authorization_header_without_a_key(web, store):
    pusher(web.url, store, key="").push_once()
    assert "Authorization" not in web.requests[0]["headers"]


@pytest.mark.parametrize("status", [401, 403, 500])
def test_server_error_status_returns_false_and_does_not_raise(store, status):
    server = FakeWebServer(status)
    try:
        assert pusher(server.url, store).push_once() is False
    finally:
        server.close()


def test_server_not_reachable_returns_false_and_does_not_raise(store):
    assert pusher("http://127.0.0.1:1/x", store, timeout=0.5).push_once() is False


def test_non_200_success_status_is_not_counted_as_pushed(store):
    server = FakeWebServer(204)
    try:
        assert pusher(server.url, store).push_once() is False
    finally:
        server.close()


def test_run_pushes_on_a_timer_until_stopped(web, store):
    p = pusher(web.url, store)
    thread = threading.Thread(target=p.run)
    thread.start()
    waiter = threading.Event()
    for _ in range(100):                                             # up to 5 s for three pushes
        if len(web.requests) >= 3:
            break
        waiter.wait(0.05)
    p.stop_event.set()
    thread.join(timeout=3)
    assert not thread.is_alive() and len(web.requests) >= 3


def test_run_does_nothing_when_url_is_empty(store):
    p = pusher("", store)
    p.run()                                                          # returns at once
    assert True
