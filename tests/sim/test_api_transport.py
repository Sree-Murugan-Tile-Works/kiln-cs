"""sim/static/api.js: the one transport the pages use (HTTP locally, a web worker in the static build).
It is run under node with a fake fetch and a fake worker. Skipped when node is not installed."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from sim.server import STATIC_DIR, create_app

API_JS = Path(STATIC_DIR) / "api.js"
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def run_node(body: str):
    """Run a snippet with ``makeApi`` in scope; the snippet ends with ``return <value>``; result comes back as JSON."""
    script = (f"const {{ makeApi }} = require({json.dumps(str(API_JS))});\n"
              f"(async () => {{ {body} }})().then((v) => console.log(JSON.stringify(v)), (e) => {{ console.error(e); process.exit(1); }});")
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@needs_node
def test_a_call_without_a_body_is_a_get_and_returns_the_json():
    assert run_node("""
        const seen = [];
        const api = makeApi({ fetchFn: async (path, options) => { seen.push([path, options]); return { ok: true, json: async () => ({ a: 1 }) }; } });
        const data = await api("/api/state?since=3");
        return { data, seen };
    """) == {"data": {"a": 1}, "seen": [["/api/state?since=3", {}]]}


@needs_node
def test_a_call_with_a_body_is_a_json_post():
    seen = run_node("""
        let captured;
        const api = makeApi({ fetchFn: async (path, options) => { captured = [path, options]; return { ok: true, json: async () => ({}) }; } });
        await api("/api/params", { kp: 2 });
        return captured;
    """)
    assert seen[0] == "/api/params"
    assert seen[1]["method"] == "POST" and seen[1]["body"] == '{"kp":2}'
    assert seen[1]["headers"]["Content-Type"] == "application/json"


@needs_node
def test_server_error_message_becomes_the_thrown_error():
    assert run_node("""
        const api = makeApi({ fetchFn: async () => ({ ok: false, statusText: "Bad", json: async () => ({ error: "kp too big" }) }) });
        try { await api("/api/params", { kp: 99 }); return "no error"; } catch (e) { return e.message; }
    """) == "kp too big"


@needs_node
def test_worker_transport_sends_method_url_and_body_and_returns_the_reply():
    out = run_node("""
        const sent = [];
        const fakeWorker = { postMessage(m) { sent.push(m); setTimeout(() => this.onmessage({ data: { id: m.id, status: 200, text: JSON.stringify({ echoed: m.url }) } }), 0); } };
        const api = makeApi({ createWorker: () => fakeWorker });
        const first = await api("/api/state");
        const second = await api("/api/command", { text: "OFF" });
        return { first, second, sent };
    """)
    assert out["first"] == {"echoed": "/api/state"} and out["second"] == {"echoed": "/api/command"}
    assert out["sent"][0]["method"] == "GET" and out["sent"][0]["body"] == ""
    assert out["sent"][1]["method"] == "POST" and out["sent"][1]["body"] == '{"text":"OFF"}'
    assert out["sent"][0]["id"] != out["sent"][1]["id"]


@needs_node
def test_worker_error_status_throws_and_replies_are_matched_by_id():
    assert run_node("""
        const fakeWorker = { postMessage(m) {
          const reply = m.url === "/api/bad" ? { id: m.id, status: 400, text: JSON.stringify({ error: "nope" }) }
                                              : { id: m.id, status: 200, text: JSON.stringify({ ok: m.url }) };
          setTimeout(() => this.onmessage({ data: reply }), m.url === "/api/slow" ? 20 : 0); } };
        const api = makeApi({ createWorker: () => fakeWorker });
        const slow = api("/api/slow");                 // answered after the next one: ids keep them apart
        const fast = api("/api/fast");
        let message = "no error";
        try { await api("/api/bad"); } catch (e) { message = e.message; }
        return { slow: await slow, fast: await fast, message };
    """) == {"slow": {"ok": "/api/slow"}, "fast": {"ok": "/api/fast"}, "message": "nope"}


@needs_node
def test_engine_status_messages_reach_the_banner_and_a_crash_rejects_waiting_calls():
    assert run_node("""
        const statuses = [];
        let worker;
        const api = makeApi({ createWorker: () => (worker = { postMessage() {} }), onEngineStatus: (t, r) => statuses.push([t, r]) });
        const pending = api("/api/state");
        worker.onmessage({ data: { type: "status", text: "Loading", ready: false } });
        worker.onmessage({ data: { type: "status", text: "Ready", ready: true } });
        worker.onerror();
        let message = "no error";
        try { await pending; } catch (e) { message = e.message; }
        return { statuses, message };
    """) == {"statuses": [["Loading", False], ["Ready", True]],
             "message": "The simulation engine could not be started in this browser."}


def test_pages_load_the_transport_before_their_own_scripts():
    app = create_app(autostart=False)
    try:
        client = app.test_client()
        for path, script in (("/", b"/static/app.js"), ("/kiln", b"/static/kiln.js")):
            page = client.get(path).data
            assert b"/static/api.js" in page
            assert page.index(b"/static/api.js") < page.index(script), path
        assert client.get("/static/api.js").status_code == 200
        for name in ("app.js", "kiln.js"):                              # neither keeps its own copy any more
            assert "async function api(" not in (Path(STATIC_DIR) / name).read_text(encoding="utf-8")
    finally:
        app.config["RUNNER"].stop()
        app.config["KILN_RUNNER"].stop()
