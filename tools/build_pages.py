"""
Build the browser-only version of the simulation into a folder that GitHub Pages (or any static host) can serve.

    python tools/build_pages.py                 # writes ./site
    python tools/build_pages.py --out some/dir

What it writes:

    index.html, kiln.html, about.html   the three pages, with addresses made relative so they work under any
                                        sub-path (https://<user>.github.io/<repo>/) and marked data-build="static"
    static/                             everything from sim/static/ (scripts, styles, the bundled Pyodide runtime,
                                        the web worker)
    static/pysrc.zip                    the Python sources the worker unpacks and runs (sim/ and the fan-ctrl modules)
    .nojekyll                           tells GitHub Pages to serve the files as they are

Preview locally:  python -m http.server 5003 --directory site     then open http://127.0.0.1:5003
"""
import argparse
import shutil
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
STATIC_SRC = REPO / "sim" / "static"

# Server address -> file in the static build. Must match SITE_PAGES in sim/static/nav.js (a test checks it).
PAGES = {"/": "index.html", "/kiln": "kiln.html", "/about": "about.html"}

# Python the worker needs. Flask, matplotlib and the report/analysis tools stay out: they are not needed in the
# browser and matplotlib is not part of the base Pyodide runtime.
SIM_EXCLUDED = {"server.py", "report.py", "analysis.py", "pid_edge_cases.py"}
FAN_CTRL_MODULES = ("calculation.py", "command.py", "config.py", "fan_drive.py", "pid.py", "utils.py")


def to_static_html(html: str) -> str:
    """Make a page from sim/static work as a plain file: relative addresses and the static-build marker."""
    marker = '<html lang="en">'
    if html.count(marker) != 1:
        raise ValueError("expected exactly one <html lang=\"en\"> tag")
    html = html.replace(marker, '<html lang="en" data-build="static" data-worker="static/worker.js">')
    html = html.replace('"/static/', '"static/')
    for server_path, file_name in PAGES.items():
        html = html.replace(f'href="{server_path}"', f'href="{file_name}"')
    if '"/static/' in html:
        raise ValueError("an absolute /static/ address is left in the page")
    return html


def python_sources() -> list[tuple[Path, str]]:
    """(file on disk, path inside the zip) for every Python file the browser build runs."""
    files = []
    for path in sorted((REPO / "sim").glob("*.py")):
        if path.name not in SIM_EXCLUDED:
            files.append((path, f"sim/{path.name}"))
    for path in sorted((REPO / "sim" / "kiln").glob("*.py")):
        files.append((path, f"sim/kiln/{path.name}"))
    for name in FAN_CTRL_MODULES:
        files.append((REPO / "fan-ctrl" / name, f"fan-ctrl/{name}"))
    return files


def write_python_zip(target: Path) -> None:
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, name in python_sources():
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))     # fixed time: same input, same zip
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, path.read_bytes())


def build(out: Path) -> Path:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    pages = set(PAGES.values())
    shutil.copytree(STATIC_SRC, out / "static", ignore=lambda folder, names: [n for n in names if Path(folder) == STATIC_SRC and n in pages])
    for file_name in pages:
        html = (STATIC_SRC / file_name).read_text(encoding="utf-8")
        (out / file_name).write_text(to_static_html(html), encoding="utf-8", newline="\n")
    write_python_zip(out / "static" / "pysrc.zip")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the browser-only simulation for static hosting")
    parser.add_argument("--out", type=Path, default=REPO / "site")
    out = build(parser.parse_args().out)
    total = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print(f"Built {out} ({total / 1e6:.1f} MB). Preview: python -m http.server 5003 --directory {out}")


if __name__ == "__main__":
    main()
