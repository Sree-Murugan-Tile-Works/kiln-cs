"""Ready-made models placed on the end face of a part (the `imports:` list in `model/duct.yaml`).

Today there is one source, `scan_tunnel`: the clean metal tunnel of Scan Studio (`scan_studio/model/tunnel.yaml`, built by
`scan_studio.tunnel`). Its own frame has the origin on the centre line at the middle of its start face, `y` along the tunnel,
`x` across and `z` up. Placing it means: turn it about Z so its `y` points away from the part, and move its start face onto
the part's end face. The turn and the move are done here, in Python; the browser gets the finished positions in the
duct model's frame (millimetres, Z up) and only draws them (`scan_studio/static/js/tunnel_model.js`, served at
`/shared/tunnel_model.js`).

Vertically the tunnel sits with the inside of its floor on the model's floor (`floor_z`), the same way the owner measures
heights. That, and the end face it sits on, are assumptions until the owner says how the two tunnels really meet.
These imports appear in the viewer and in the Fusion 360 export (`fusion_metal.py`); the face selection and the
dimension table do not include them yet.
"""
from __future__ import annotations

import numpy as np

from .geometry import _Frame
from .spec import AXES, Import, Spec

SOURCE_BUILDERS = {}


def _scan_tunnel(tunnel_yaml=None) -> dict:
    """The metal tunnel model from Scan Studio, in its own frame, with the P1 / P2 markers saved in Scan Studio."""
    from scan_studio.scan import load_taps
    from scan_studio.server import DEFAULT_SCAN_DIR
    from scan_studio.tunnel import DEFAULT_SPEC, build_tunnel, load_spec     # imported here: Scan Studio stays optional
    return build_tunnel(load_spec(tunnel_yaml or DEFAULT_SPEC), load_taps(DEFAULT_SCAN_DIR))


SOURCE_BUILDERS["scan_tunnel"] = _scan_tunnel


def _rotation(direction) -> np.ndarray:
    """3x3 turn about Z that takes the tunnel's own +y onto the horizontal `direction`."""
    dx, dy = direction[0], direction[1]
    return np.array([[dy, dx, 0.0], [-dx, dy, 0.0], [0.0, 0.0, 1.0]])


def attach_point(spec: Spec, item: Import) -> tuple[np.ndarray, np.ndarray]:
    """(point, direction): the middle of the part's end face, and the way the imported model runs away from it."""
    part = spec.part(item.part)
    frame = _Frame(part)
    if item.end == "end":
        return frame.origin + frame.axis * part.length, frame.axis
    return frame.origin.copy(), -frame.axis


def placement(spec: Spec, item: Import, size: float, wall: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(turn, origin, direction): a point p of the imported model lands at `turn @ p + origin` in the duct model."""
    point, direction = attach_point(spec, item)
    # inside of the floor on the model's floor: the centre line is half the outside size, less the wall, above it
    lift = spec.floor_z + size / 2 - wall
    return _rotation(direction), np.array([point[0], point[1], lift]) + np.array(item.offset), direction


def fusion_imports(spec: Spec, tunnel_yaml=None) -> list:
    """Every import as build steps for the Fusion 360 script (see `fusion_metal.py`)."""
    if not spec.imports:
        return []
    from scan_studio.scan import load_taps                                    # imported here: Scan Studio stays optional
    from scan_studio.server import DEFAULT_SCAN_DIR
    from scan_studio.tunnel import DEFAULT_SPEC, load_spec

    from .fusion_metal import metal_data
    tunnel = load_spec(tunnel_yaml or DEFAULT_SPEC)
    out = []
    for item in spec.imports:                                                 # the only source is the scan tunnel
        turn, origin, _ = placement(spec, item, tunnel["size"], tunnel["wall"])
        frame = {"origin_mm": origin.round(4).tolist(), "x": (turn @ [-1.0, 0.0, 0.0] + 0.0).tolist(),
                 "y": [0.0, 0.0, 1.0], "z": (turn @ [0.0, 1.0, 0.0] + 0.0).tolist()}
        out.append(metal_data(item.id, item.material, tunnel, frame, load_taps(DEFAULT_SCAN_DIR)))
    return out


def place_import(spec: Spec, item: Import, tunnel_yaml=None) -> dict:
    """The import as a JSON-ready dict: the model with all positions already in the duct model's frame."""
    model = SOURCE_BUILDERS[item.source](tunnel_yaml)
    turn, origin, direction = placement(spec, item, model["size_mm"], model["wall_mm"])

    def move(flat) -> list:
        local = np.array(flat, dtype=float).reshape(-1, 3)
        return (local @ turn.T + origin).round(1).ravel().tolist() if len(local) else []

    placed = dict(model)
    placed["positions"] = move(model["positions"])
    for key in ("strips", "grille", "cover"):
        placed[key] = {"positions": move(model[key]["positions"]), "indices": model[key]["indices"]}
    placed["taps"] = [{**tap, "point_mm": move(tap["point_mm"]), "ring": move(tap["ring"])} for tap in model["taps"]]
    start, end = model["attach"]["start"], model["attach"]["end"]
    placed["attach"] = {
        "start": {**start, "point_mm": (np.array(start["point_mm"]) @ turn.T + origin).round(1).tolist(),
                  "normal": (np.array(start["normal"]) @ turn.T).round(6).tolist()},
        "end": {**end, "point_mm": (np.array(end["point_mm"]) @ turn.T + origin).round(1).tolist(),
                "normal": (np.array(end["normal"]) @ turn.T).round(6).tolist()}}
    return {"id": item.id, "label": item.label, "source": item.source, "material": item.material, "note": item.note, "part": item.part, "end": item.end,
            "direction": direction.tolist(), "origin_mm": origin.round(1).tolist(), "model": placed}


def build_imports(spec: Spec, tunnel_yaml=None) -> list:
    return [place_import(spec, item, tunnel_yaml) for item in spec.imports]


def import_bounds(imports: list) -> tuple | None:
    """(min, max) over the shells of all imports, or None when there are none."""
    boxes = [np.array(i["model"]["positions"]).reshape(-1, 3) for i in imports]
    if not boxes:
        return None
    stacked = np.vstack(boxes)
    return stacked.min(axis=0), stacked.max(axis=0)
