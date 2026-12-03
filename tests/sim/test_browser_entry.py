"""The browser build must run with only the Python standard library: no Flask, no matplotlib, and no sqlite3
(Pyodide ships that separately). A fresh interpreter blocks those modules and runs the real entry point."""
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

SCRIPT = r"""
import json, sys
for name in ("flask", "matplotlib", "sqlite3", "numpy"):
    sys.modules[name] = None                      # importing any of these now raises ImportError
sys.path.insert(0, sys.argv[1])
from sim.browser_entry import create_api
import threading
before = threading.active_count()
api = create_api()
assert threading.active_count() == before, "the browser build must not start threads"
api.tick(2.0)
status, text = api.handle_json("GET", "/api/state")
state = json.loads(text)
status_k, text_k = api.handle_json("GET", "/api/kiln/state")
status_p, text_p = api.handle_json("POST", "/api/params", json.dumps({"kp": 2.0}))
print(json.dumps({"state": status, "records": len(state["records"]), "kiln": status_k,
                  "kiln_records": len(json.loads(text_k)["records"]), "params": status_p,
                  "kp": json.loads(text_p)["values"]["kp"]}))
"""


def test_entry_point_runs_without_flask_matplotlib_sqlite3_or_threads():
    result = subprocess.run([sys.executable, "-c", SCRIPT, str(REPO)], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["state"] == 200 and out["records"] > 0
    assert out["kiln"] == 200 and out["kiln_records"] > 0
    assert out["params"] == 200 and out["kp"] == 2.0


def test_server_and_runner_stay_importable_from_the_old_place():
    from sim.server import SimRunner as FromServer, SPEEDS, MAX_SCANS_PER_TICK
    from sim.runner import SimRunner as FromRunner, SPEEDS as RunnerSpeeds
    assert FromServer is FromRunner and SPEEDS == RunnerSpeeds and MAX_SCANS_PER_TICK > 0
