"""
The simulation's web API, independent of any web framework.

Both ways of serving the simulation use this one module, so they cannot drift apart:

* ``sim.server`` (Flask, on the dev machine) passes each ``/api/...`` request to ``SimApi.handle``;
* the browser-only build (GitHub Pages) runs it inside Pyodide through ``SimApi.handle_json``,
  with no server at all.

``handle`` takes a method, a path and an optional JSON body and returns ``(status, payload)``.
Bad input gives status 400 with ``{"error": message}``; nothing is changed in that case.
"""
import json
from urllib.parse import parse_qs, urlsplit

from sim.instruments import FAULTS
from sim.loop import CHANNELS
from sim.params import make_params, params_to_dict, specs_as_dicts

NOT_FOUND, METHOD_NOT_ALLOWED, BAD_REQUEST, OK = 404, 405, 400, 200


class ApiError(Exception):
    """A request the caller got wrong; becomes a 400 response with the message."""


def _object(body) -> dict:
    """A JSON object from the body; anything else counts as an empty one."""
    return body if isinstance(body, dict) else {}


def _since(query: dict) -> float:
    """The ``since`` query value as a float; a missing or unreadable one means -1 (everything)."""
    try:
        return float(query.get("since", -1.0))
    except (TypeError, ValueError):
        return -1.0


class SimApi:
    """Routes for the exhaust-path simulation (``runner``) and the whole-kiln simulation (``kiln``)."""

    def __init__(self, runner, kiln):
        self.runner = runner
        self.kiln = kiln
        self._routes = {
            "/api/specs": {"GET": self._specs},
            "/api/state": {"GET": self._state},
            "/api/params": {"POST": self._params},
            "/api/command": {"POST": self._command},
            "/api/fault": {"POST": self._fault},
            "/api/control": {"POST": self._control},
            "/api/kiln/state": {"GET": self._kiln_state},
            "/api/kiln/params": {"POST": self._kiln_params},
            "/api/kiln/upset": {"POST": self._kiln_upset},
            "/api/kiln/control": {"POST": self._kiln_control},
        }

    # ------------------------------------------------------------------ entry points
    def handle(self, method: str, path: str, body=None, query: dict | None = None) -> tuple[int, dict]:
        handlers = self._routes.get(path)
        if handlers is None:
            return NOT_FOUND, {"error": f"no such route: {path}"}
        handler = handlers.get(method.upper())
        if handler is None:
            return METHOD_NOT_ALLOWED, {"error": f"{method} is not allowed on {path}"}
        try:
            return OK, handler(body, query or {})
        except ApiError as exc:
            return BAD_REQUEST, {"error": str(exc)}

    def handle_json(self, method: str, url: str, body_text: str = "") -> tuple[int, str]:
        """The same, for callers that only have text (the browser): URL with query in, JSON text out."""
        parts = urlsplit(url)
        query = {key: values[-1] for key, values in parse_qs(parts.query).items()}
        try:
            body = json.loads(body_text) if body_text else None
        except ValueError:
            body = None                                           # unreadable JSON is treated as no body
        status, payload = self.handle(method, parts.path, body, query)
        return status, json.dumps(payload)

    def tick(self, wall_s: float) -> None:
        """Advance both simulations by ``wall_s`` seconds of real time (the browser calls this from a timer)."""
        self.runner.tick(wall_s)
        self.kiln.tick(wall_s)

    # ------------------------------------------------------------------ exhaust-path simulation
    def _specs(self, body, query):
        return {"specs": specs_as_dicts(), "defaults": params_to_dict(make_params()),
                "channels": list(CHANNELS), "faults": list(FAULTS)}

    def _state(self, body, query):
        return self.runner.snapshot(since=_since(query))

    def _params(self, body, query):
        body = _object(body)
        if body.get("reset") is True:
            self.runner.reset_params()
        else:
            try:
                self.runner.update_params(body)
            except (ValueError, TypeError) as exc:
                raise ApiError(str(exc)) from exc
        return {"values": self.runner.snapshot()["values"]}

    def _command(self, body, query):
        self.runner.set_command(str(_object(body).get("text", "")))
        return {"command": self.runner.command_text}

    def _fault(self, body, query):
        body = _object(body)
        try:
            if "fault" in body:
                self.runner.set_fault(body.get("channel"), body["fault"])
            if "offset" in body:
                self.runner.set_offset(body.get("channel"), float(body["offset"]))
        except (ValueError, TypeError) as exc:
            raise ApiError(str(exc)) from exc
        return {"faults": self.runner.faults, "offsets": self.runner.offsets}

    def _control(self, body, query):
        body = _object(body)
        try:
            self.runner.control(body.get("action", "none"), body.get("speed"))
        except ValueError as exc:
            raise ApiError(str(exc)) from exc
        return {"running": self.runner.running, "speed": self.runner.speed}

    # ------------------------------------------------------------------ whole-kiln simulation
    def _kiln_state(self, body, query):
        return self.kiln.snapshot(since=_since(query))

    def _kiln_params(self, body, query):
        if not isinstance(body, dict):
            raise ApiError("expected a JSON object of control values")
        try:
            self.kiln.set_controls(body)
        except (ValueError, TypeError) as exc:
            raise ApiError(str(exc)) from exc
        return {"controls": self.kiln.controls}

    def _kiln_upset(self, body, query):
        try:
            result = self.kiln.upset(_object(body))
        except (ValueError, TypeError) as exc:
            raise ApiError(str(exc)) from exc
        return {"ok": True, **result}

    def _kiln_control(self, body, query):
        body = _object(body)
        try:
            self.kiln.control(body.get("action", "none"), body.get("speed"))
        except ValueError as exc:
            raise ApiError(str(exc)) from exc
        return {"running": self.kiln.running, "speed": self.kiln.speed}
