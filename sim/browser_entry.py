"""
Entry point for the browser-only build (GitHub Pages): the whole simulation inside Pyodide, no server.

The page's web worker imports this module and calls ``create_api()``; after that it only calls
``api.handle_json(method, url, body)`` for each request and ``api.tick(seconds)`` from a timer.

Nothing here imports Flask or matplotlib. ``fan-ctrl/config.py`` does ``import sqlite3`` at the top, but the
simulation only reads its table of default constants and never opens a database; Pyodide ships sqlite3 as a
separate download, so where it is missing a stand-in module is registered instead of bundling that package.
"""
import sys
import types


def _allow_missing_sqlite3() -> None:
    try:
        import sqlite3  # noqa: F401
    except ImportError:
        stand_in = types.ModuleType("sqlite3")
        stand_in.Connection = type("Connection", (), {})          # config.py names it in signatures, so it must exist
        sys.modules["sqlite3"] = stand_in                         # never used: no database is opened


_allow_missing_sqlite3()

from sim.kiln_runner import KilnRunner   # noqa: E402  (after the sqlite3 stand-in on purpose)
from sim.runner import SimRunner         # noqa: E402
from sim.web_api import SimApi           # noqa: E402


def create_api() -> SimApi:
    """A fresh pair of simulations with no background threads; the caller advances them with ``tick``."""
    return SimApi(SimRunner(autostart=False), KilnRunner(autostart=False))
