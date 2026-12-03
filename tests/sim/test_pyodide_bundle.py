"""The bundled Pyodide runtime (sim/static/pyodide/) must be exactly the files that were checked when it was added."""
import base64
import hashlib
from pathlib import Path

import pytest

from sim.server import STATIC_DIR

BUNDLE = Path(STATIC_DIR) / "pyodide"
REQUIRED = ("pyodide.asm.wasm", "python_stdlib.zip", "pyodide.asm.mjs", "pyodide-lock.json", "pyodide.mjs")


def _expected() -> dict[str, tuple[int, str]]:
    table = {}
    for line in (BUNDLE / "CHECKSUMS.txt").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            name, size, digest = line.split()
            table[name] = (int(size), digest)
    return table


def test_checksum_list_covers_every_required_file():
    assert set(_expected()) == set(REQUIRED)


@pytest.mark.parametrize("name", REQUIRED)
def test_each_file_is_unchanged(name):
    size, digest = _expected()[name]
    data = (BUNDLE / name).read_bytes()
    assert len(data) == size, f"{name}: size changed"
    assert base64.b64encode(hashlib.sha256(data).digest()).decode() == digest, f"{name}: content changed"


def test_licence_and_source_are_recorded():
    note = (BUNDLE / "README.md").read_text(encoding="utf-8")
    assert "MPL-2.0" in note and "314.0.8" in note and "cdn.jsdelivr.net" in note
