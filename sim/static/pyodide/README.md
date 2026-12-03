# Pyodide runtime (third party)

These five files are the unmodified runtime of [Pyodide](https://github.com/pyodide/pyodide), Python compiled to
WebAssembly. The GitHub Pages build of the simulation uses it to run the same Python (`sim/`, `fan-ctrl/`) inside the
visitor's browser, so no server is needed.

- Source: the official npm package `pyodide`, version **314.0.8**, fetched from `https://cdn.jsdelivr.net/npm/pyodide@314.0.8/`
- Licence: **MPL-2.0** (Pyodide itself); it bundles CPython (PSF licence) and other components under their own licences
  (see https://pyodide.org and the project repository)
- Fetched 2026-12-03; every file was checked against the SHA-256 listed by jsDelivr for that version

| File | Bytes | SHA-256 (base64) |
|---|---|---|
| `pyodide.asm.wasm` | 9597892 | in `CHECKSUMS.txt` |
| `python_stdlib.zip` | 2545550 | in `CHECKSUMS.txt` |
| `pyodide.asm.mjs` | 1250259 | in `CHECKSUMS.txt` |
| `pyodide-lock.json` | 119077 | in `CHECKSUMS.txt` |
| `pyodide.mjs` | 17758 | in `CHECKSUMS.txt` |

Checksums are in `CHECKSUMS.txt` next to this file. `tests/sim/test_pyodide_bundle.py` re-checks them, so a changed
or damaged file is noticed.

To upgrade: download the same five files for the new version from the same place, update `CHECKSUMS.txt` and the
version above, and check the pages in a browser. Do not edit the files by hand.
