"""Sketches drawn on faces: validation and storage (`model/sketches.yaml`).

A sketch belongs to one planar face (`part/face`) and holds shapes in that face's local millimetres:
`a` runs along the face's u axis and `b` along its v axis, measured from the face centre
(see the `plane` of each face in the model API).

Shapes:
  line      {type, a1, b1, a2, b2}
  rect      {type, a, b, w, h}        a, b = the corner with the smallest coordinates
  circle    {type, a, b, r}           centre and radius
  polyline  {type, points: [[a, b], ...]}   at least two points
"""
from __future__ import annotations

import math
from pathlib import Path

import yaml

SKETCHES_FILE = "sketches.yaml"

# shape type -> {field: must_be_positive}
NUMERIC_FIELDS = {
    "line": {"a1": False, "b1": False, "a2": False, "b2": False},
    "rect": {"a": False, "b": False, "w": True, "h": True},
    "circle": {"a": False, "b": False, "r": True},
}


class SketchError(ValueError):
    """The sketch data breaks a rule; the message says which sketch and shape."""


def _number(value, where: str, positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise SketchError(f"{where}: expected a number, got {value!r}")
    if positive and value <= 0:
        raise SketchError(f"{where}: must be greater than 0, got {value}")
    return float(value)


def validate_shape(shape: dict, where: str) -> dict:
    if not isinstance(shape, dict):
        raise SketchError(f"{where}: expected a mapping")
    kind = shape.get("type")
    if kind == "polyline":
        points = shape.get("points")
        if not isinstance(points, list) or len(points) < 2:
            raise SketchError(f"{where}: a polyline needs at least 2 points")
        clean = []
        for i, point in enumerate(points):
            if not isinstance(point, (list, tuple)) or len(point) != 2:
                raise SketchError(f"{where}.points[{i}]: expected [a, b]")
            clean.append([_number(point[0], f"{where}.points[{i}][0]"), _number(point[1], f"{where}.points[{i}][1]")])
        return {"type": "polyline", "points": clean}
    if kind not in NUMERIC_FIELDS:
        raise SketchError(f"{where}.type: must be one of {sorted([*NUMERIC_FIELDS, 'polyline'])}, got {kind!r}")
    clean = {"type": kind}
    for field, positive in NUMERIC_FIELDS[kind].items():
        clean[field] = _number(shape.get(field), f"{where}.{field}", positive)
    return clean


def validate_sketches(data) -> list[dict]:
    """Check the payload `{"sketches": [...]}` and return the cleaned list. Raises SketchError."""
    if not isinstance(data, dict) or not isinstance(data.get("sketches"), list):
        raise SketchError("expected {'sketches': [...]}")
    cleaned, seen = [], set()
    for i, sketch in enumerate(data["sketches"]):
        if not isinstance(sketch, dict):
            raise SketchError(f"sketches[{i}]: expected a mapping")
        sid = sketch.get("id")
        if not isinstance(sid, str) or not sid:
            raise SketchError(f"sketches[{i}].id: needs a non-empty text")
        if sid in seen:
            raise SketchError(f"sketches: duplicate id {sid!r}")
        seen.add(sid)
        face = sketch.get("face")
        if not isinstance(face, str) or "/" not in face:
            raise SketchError(f"sketch '{sid}'.face: expected 'part/face', got {face!r}")
        shapes = sketch.get("shapes", [])
        if not isinstance(shapes, list):
            raise SketchError(f"sketch '{sid}'.shapes: expected a list")
        cleaned.append({
            "id": sid, "name": str(sketch.get("name", sid)), "face": face, "note": str(sketch.get("note", "")),
            "shapes": [validate_shape(s, f"sketch '{sid}'.shapes[{j}]") for j, s in enumerate(shapes)],
        })
    return cleaned


def load_sketches(path: str | Path) -> list[dict]:
    """Saved sketches, or an empty list when the file does not exist yet."""
    path = Path(path)
    if not path.exists():
        return []
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {"sketches": []}
    except yaml.YAMLError as exc:
        raise SketchError(f"{path.name}: invalid YAML: {exc}") from exc
    return validate_sketches(raw)


def save_sketches(path: str | Path, sketches: list[dict]) -> None:
    """Write sketches atomically (temp file then rename) so a crash cannot leave half a file."""
    path = Path(path)
    temp = path.with_suffix(".tmp")
    temp.write_text(yaml.safe_dump({"sketches": sketches}, sort_keys=False, allow_unicode=True), encoding="utf-8")
    temp.replace(path)
