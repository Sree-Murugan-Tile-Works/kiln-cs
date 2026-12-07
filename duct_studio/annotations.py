"""Saved dimension annotations: two points in spec millimetres and a label (`model/annotations.yaml`).

The server computes `value_mm` (the straight-line distance) itself, so the stored number can never
disagree with the points.
"""
from __future__ import annotations

import math
from pathlib import Path

import yaml

ANNOTATIONS_FILE = "annotations.yaml"


class AnnotationError(ValueError):
    """The annotation data breaks a rule; the message says which one."""


def _point(value, where: str) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise AnnotationError(f"{where}: expected [x, y, z], got {value!r}")
    out = []
    for i, v in enumerate(value):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise AnnotationError(f"{where}[{i}]: expected a number, got {v!r}")
        out.append(round(float(v), 2))
    return out


def validate_annotations(data) -> list[dict]:
    """Check `{"annotations": [...]}` and return the cleaned list with `value_mm` filled in."""
    if not isinstance(data, dict) or not isinstance(data.get("annotations"), list):
        raise AnnotationError("expected {'annotations': [...]}")
    cleaned, seen = [], set()
    for i, item in enumerate(data["annotations"]):
        if not isinstance(item, dict):
            raise AnnotationError(f"annotations[{i}]: expected a mapping")
        aid = item.get("id")
        if not isinstance(aid, str) or not aid:
            raise AnnotationError(f"annotations[{i}].id: needs a non-empty text")
        if aid in seen:
            raise AnnotationError(f"annotations: duplicate id {aid!r}")
        seen.add(aid)
        p0, p1 = _point(item.get("p0"), f"annotation '{aid}'.p0"), _point(item.get("p1"), f"annotation '{aid}'.p1")
        distance = math.dist(p0, p1)
        if distance == 0:
            raise AnnotationError(f"annotation '{aid}': the two points are the same")
        cleaned.append({"id": aid, "label": str(item.get("label", aid)), "p0": p0, "p1": p1,
                        "value_mm": round(distance, 2), "note": str(item.get("note", ""))})
    return cleaned


def load_annotations(path: str | Path) -> list[dict]:
    path = Path(path)
    if not path.exists():
        return []
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {"annotations": []}
    except yaml.YAMLError as exc:
        raise AnnotationError(f"{path.name}: invalid YAML: {exc}") from exc
    return validate_annotations(raw)


def save_annotations(path: str | Path, annotations: list[dict]) -> None:
    path = Path(path)
    temp = path.with_suffix(".tmp")
    temp.write_text(yaml.safe_dump({"annotations": annotations}, sort_keys=False, allow_unicode=True), encoding="utf-8")
    temp.replace(path)
