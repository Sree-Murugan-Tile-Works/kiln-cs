"""The static (GitHub Pages) build: what it writes, that the pages become relocatable, and above all that the zipped
Python sources are complete, by running them from the zip alone in a clean interpreter."""
import importlib.util
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("build_pages", REPO / "tools" / "build_pages.py")
build_pages = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_pages)


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    return build_pages.build(tmp_path_factory.mktemp("site") / "site")


def test_output_has_the_pages_assets_runtime_and_python(site):
    for name in ("index.html", "kiln.html", "about.html", ".nojekyll"):
        assert (site / name).exists(), name
    for name in ("app.js", "api.js", "worker.js", "nav.js", "style.css", "pysrc.zip",
                 "pyodide/pyodide.mjs", "pyodide/pyodide.asm.wasm", "pyodide/python_stdlib.zip", "pyodide/pyodide-lock.json"):
        assert (site / "static" / name).exists(), name
    assert not list((site / "static").glob("*.html")), "pages belong at the top, not under static/"


def test_pages_are_relocatable_and_marked_static(site):
    for name in ("index.html", "kiln.html", "about.html"):
        text = (site / name).read_text(encoding="utf-8")
        assert 'data-build="static"' in text and 'data-worker="static/worker.js"' in text
        assert '"/static/' not in text
        assert not re.search(r'(?:href|src)="/', text), f"{name} still has a root-relative address"
    assert 'href="kiln.html"' in (site / "about.html").read_text(encoding="utf-8")


def test_page_map_matches_the_side_menu():
    nav = (REPO / "sim" / "static" / "nav.js").read_text(encoding="utf-8")
    entries = re.findall(r'\{ path: "([^"]+)", file: "([^"]+)"', nav)
    assert dict(entries) == build_pages.PAGES


def test_transform_refuses_a_page_it_cannot_handle():
    with pytest.raises(ValueError):
        build_pages.to_static_html("<html><body></body></html>")


def test_zip_is_reproducible_and_leaves_out_server_and_report_code(tmp_path):
    first, second = tmp_path / "a.zip", tmp_path / "b.zip"
    build_pages.write_python_zip(first)
    build_pages.write_python_zip(second)
    assert first.read_bytes() == second.read_bytes()
    names = set(zipfile.ZipFile(first).namelist())
    assert "sim/web_api.py" in names and "sim/browser_entry.py" in names and "fan-ctrl/calculation.py" in names
    assert not names & {"sim/server.py", "sim/report.py", "sim/analysis.py", "fan-ctrl/plc.py", "fan-ctrl/main.py"}


def test_zipped_sources_run_on_their_own_without_the_repo(site, tmp_path):
    """Unpack only the zip, then run the real entry point with flask, matplotlib, sqlite3 and numpy blocked."""
    app_dir = tmp_path / "app"
    zipfile.ZipFile(site / "static" / "pysrc.zip").extractall(app_dir)
    script = r"""
import json, sys
for name in ("flask", "matplotlib", "sqlite3", "numpy"):
    sys.modules[name] = None
sys.path.insert(0, sys.argv[1])
from sim.browser_entry import create_api
api = create_api()
api.tick(3.0)
out = {}
for method, url, body in (("GET", "/api/specs", ""), ("GET", "/api/state", ""), ("GET", "/api/kiln/state", ""),
                          ("POST", "/api/command", json.dumps({"text": "MAN 300"})),
                          ("POST", "/api/kiln/upset", json.dumps({"type": "clear"}))):
    status, text = api.handle_json(method, url, body)
    out[url] = status
print(json.dumps(out))
"""
    # -I: ignore the environment and the current directory, so nothing from the repo can be picked up by accident
    result = subprocess.run([sys.executable, "-I", "-c", script, str(app_dir)], capture_output=True, text=True,
                            timeout=120, cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert set(json.loads(result.stdout).values()) == {200}


def test_worker_answers_every_message_shape_the_transport_sends():
    worker = (REPO / "sim" / "static" / "worker.js").read_text(encoding="utf-8")
    for needle in ("handle_json", "api.tick", "pysrc.zip", "unpackArchive", "type: \"status\""):
        assert needle in worker, needle
