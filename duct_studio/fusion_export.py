"""Turn the spec (and the saved sketches) into a script that rebuilds the model in Fusion 360.

Fusion cannot import a mesh as parametric geometry, so the script rebuilds every part from its
dimensions: user parameters, one component per part (extrude or loft, wall as a cut), and the saved
sketches on their face planes. See `fusion_template.py` for what runs inside Fusion.

Run `python -m duct_studio.fusion_export --out duct_fusion360.py` for a file, or use the Export
link in the viewer.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import numpy as np

from .geometry import arch_segments, build_part_mesh, opening_cutter
from .imports import fusion_imports
from .sketches import SKETCHES_FILE, load_sketches
from .spec import AXES, Part, Spec, load_spec

TEMPLATE = Path(__file__).with_name("fusion_template.py")
MM_PER_UNIT = 1.0


def parameter_name(text: str) -> str:
    """A valid Fusion parameter name: letters, digits, underscore, not starting with a digit."""
    name = re.sub(r"\W", "_", text)
    return f"_{name}" if name[0].isdigit() else name


def local_frame(part: Part) -> dict:
    """Where a part built along +Z from the origin has to go: the world axes of its local X, Y, Z.

    The spec frame (u, v, axis) is left-handed for '-' axes. Fusion needs a proper rotation, so v is
    flipped there. That is harmless because every cross-section is centred on the axis."""
    axis, u, v = (np.array(a, dtype=float) for a in AXES[part.axis])
    y = v if np.dot(np.cross(u, v), axis) > 0 else -v
    return {"origin_mm": [float(x) for x in part.origin], "x": u.tolist(), "y": y.tolist(), "z": axis.tolist()}


def _opening_data(spec: Spec, part: Part, frame: dict) -> list[dict]:
    """Each opening of the part as a cut: its profile in the part's local frame (mm), which of the local
    planes (YZ, XZ or XY) it lies parallel to, and where along that plane's normal it sits."""
    rot = np.column_stack([frame["x"], frame["y"], frame["z"]])      # local axes as columns
    out = []
    for opening in (o for o in spec.openings if o.part == part.id):
        cutter = opening_cutter(part, opening, spec.floor_z)
        local = (np.array(cutter["profile_mm"]) - np.array(frame["origin_mm"])) @ rot
        normal = rot.T @ np.array(cutter["t"])                        # the hole's direction, in local axes
        column = int(np.argmax(np.abs(normal)))                       # local X, Y or Z: the sketch plane's normal
        out.append({"id": opening.id, "plane": ("YZ", "XZ", "XY")[column],
                    "offset_mm": round(float(local[0][column]), 4),
                    "profile_mm": [[round(float(x), 4) for x in q] for q in local],
                    "width_mm": cutter["width_mm"]})
    return out


def _part_data(part: Part, taken: set[str]) -> tuple[dict, list[dict]]:
    base = parameter_name(part.id)
    names = {"length": f"{base}_length"}
    values = {"length": (part.length, f"{part.id}: length")}
    if part.kind == "round_tube":
        names["od"] = f"{base}_od"
        values["od"] = (part.od, f"{part.id}: outer diameter")
        if part.od_end != part.od:
            names["od_end"] = f"{base}_od_end"
            values["od_end"] = (part.od_end, f"{part.id}: outer diameter at the end")
        tapered = part.od_end != part.od
    elif part.kind == "arch_tube":
        names.update(w=f"{base}_in_w", h=f"{base}_in_h")
        values["w"] = (part.inside_size[0], f"{part.id}: inside width (the arch is a half circle of this width)")
        values["h"] = (part.inside_size[1], f"{part.id}: inside height, arch included (drawn from numbers, not linked)")
        tapered = False
    else:
        names.update(w=f"{base}_w", d=f"{base}_d")
        values["w"] = (part.size[0], f"{part.id}: outer width (spec u)")
        values["d"] = (part.size[1], f"{part.id}: outer depth (spec v)")
        tapered = tuple(part.size_end) != tuple(part.size)
        if tapered:
            names.update(w_end=f"{base}_w_end", d_end=f"{base}_d_end")
            values["w_end"] = (part.size_end[0], f"{part.id}: outer width at the end")
            values["d_end"] = (part.size_end[1], f"{part.id}: outer depth at the end")
    if part.wall > 0:
        names["wall"] = f"{base}_wall"
        values["wall"] = (part.wall, f"{part.id}: wall thickness")
    clash = taken & set(names.values())
    if clash:
        raise ValueError(f"parameter names clash after cleaning ids: {sorted(clash)}")
    taken.update(names.values())
    parameters = [{"name": names[k], "value_mm": round(values[k][0], 4), "comment": values[k][1]} for k in names]
    data = {
        "id": part.id, "label": part.label, "kind": part.kind, "material": part.material, "wall": part.wall,
        "length": part.length, "tapered": tapered, "params": names, "frame": local_frame(part),
        "od": part.od, "od_end": part.od_end,
        "size": list(part.size) if part.size else None, "size_end": list(part.size_end) if part.size_end else None,
    }
    if part.kind == "arch_tube":
        data["arch"] = _arch_local(part, data["frame"])
        data["closed_start"], data["closed_end"] = part.closed_start, part.closed_end
    return data, parameters


def _arch_local(part: Part, frame: dict) -> dict:
    """The arch outlines from `arch_segments` in the part's local frame (x, y of the component's XY plane)."""
    origin = np.array(frame["origin_mm"])
    x, y = np.array(frame["x"]), np.array(frame["y"])

    def local(point):
        rel = np.array(point) - origin
        return [round(float(rel @ x), 4), round(float(rel @ y), 4)]

    return {key: [{k: (local(v) if k != "type" else v) for k, v in segment.items()} for segment in segments]
            for key, segments in arch_segments(part).items()}


def _sketch_data(spec: Spec, sketches: list[dict]) -> list[dict]:
    """Saved sketches with the world frame of their face (face-local a, b become the component's X, Y)."""
    planes = {}
    for part in spec.parts:
        for face in build_part_mesh(part)["faces"]:
            if face["plane"]:
                planes[face["id"]] = face["plane"]
    out = []
    for sketch in sketches:
        plane = planes.get(sketch["face"])
        if plane is None:
            continue   # the face is gone or curved; the viewer already flags it
        out.append({"name": sketch["name"], "face": sketch["face"], "shapes": sketch["shapes"],
                    "frame": {"origin_mm": plane["origin"], "x": plane["u"], "y": plane["v"], "z": plane["normal"]}})
    return out


def export_data(spec: Spec, sketches: list[dict] | None = None) -> dict:
    parts, parameters, taken = [], [], set()
    for part in spec.parts:
        data, params = _part_data(part, taken)
        data["openings"] = _opening_data(spec, part, data["frame"])
        parts.append(data)
        parameters += params
    return {"name": spec.name, "units": "mm", "parts": parts, "parameters": parameters,
            "sketches": _sketch_data(spec, sketches or []), "metal": fusion_imports(spec)}


def generate_script(spec: Spec, sketches: list[dict] | None = None) -> str:
    """The complete Fusion 360 script text."""
    data = json.dumps(export_data(spec, sketches), indent=1)
    if "'''" in data:
        raise ValueError("spec text contains triple quotes and cannot be embedded")
    return TEMPLATE.read_text(encoding="utf-8").replace("@@DATA@@", data)


def main(argv=None) -> int:
    from .server import DEFAULT_MODEL_DIR, SPEC_FILE
    parser = argparse.ArgumentParser(description="Write the Fusion 360 script for the current model.")
    parser.add_argument("--model-dir", default=str(DEFAULT_MODEL_DIR))
    parser.add_argument("--out", default="duct_fusion360.py")
    args = parser.parse_args(argv)
    model_dir = Path(args.model_dir)
    spec = load_spec(model_dir / SPEC_FILE)
    Path(args.out).write_text(generate_script(spec, load_sketches(model_dir / SKETCHES_FILE)), encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
