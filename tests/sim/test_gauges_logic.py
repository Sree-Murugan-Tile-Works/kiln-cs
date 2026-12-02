"""Pure dial logic in sim/static/gauges.js (range state, tick values), run under node.
Skipped when node is not installed. Also pins the status names the dials rely on."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from sim.server import STATIC_DIR

GAUGES_JS = Path(STATIC_DIR) / "gauges.js"
APP_JS = Path(STATIC_DIR) / "app.js"
LOOP_PY = Path(STATIC_DIR).parent / "loop.py"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def run_node(expression: str):
    script = f"const G = require({json.dumps(str(GAUGES_JS))}); console.log(JSON.stringify({expression}));"
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30, check=True)
    return json.loads(result.stdout)


@needs_node
@pytest.mark.parametrize("value, expected", [
    (-0.1, "below"), (0, "in"), (125, "in"), (250, "in"), (250.1, "above"), (None, "none"),
])
def test_range_state(value, expected):
    assert run_node(f"G.rangeState({json.dumps(value)}, 0, 250)") == expected


@needs_node
def test_range_state_treats_nan_as_no_value():
    assert run_node("G.rangeState(NaN, 0, 250)") == "none"


@needs_node
@pytest.mark.parametrize("lo, hi, expected", [
    (0, 450, [0, 100, 200, 300, 400]),
    (0, 250, [0, 50, 100, 150, 200, 250]),
    (0, 100, [0, 20, 40, 60, 80, 100]),
    (0, 8, [0, 2, 4, 6, 8]),
])
def test_ticks_are_round_numbers_inside_the_scale(lo, hi, expected):
    assert run_node(f"G.niceTicks({lo}, {hi}).ticks") == expected


@needs_node
def test_ticks_never_exceed_the_limit():
    for hi in (3, 7.5, 60, 333, 1500):
        assert len(run_node(f"G.niceTicks(0, {hi}).ticks")) <= 6


def test_status_names_used_by_dials_exist_in_the_simulation():
    used = set(re.findall(r"\b(OFF_SAFE_RPM|SENSOR_FAULT_SAFE_RPM)\b", APP_JS.read_text(encoding="utf-8")))
    assert used == {"OFF_SAFE_RPM", "SENSOR_FAULT_SAFE_RPM"}
    loop = LOOP_PY.read_text(encoding="utf-8")
    for name in used:
        assert f'"{name}"' in loop
