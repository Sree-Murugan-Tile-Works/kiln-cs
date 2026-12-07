"""Wavefront OBJ export of the whole model (millimetres), a fallback for Fusion's Insert > Insert Mesh.

OBJ is a plain mesh: Fusion imports it as a mesh body, not as editable parametric geometry.
Each part is an object (`o part_id`) and each named face a group (`g part_id/face`)."""
from __future__ import annotations

import numpy as np


def to_obj(model: dict) -> str:
    lines = [f"# {model['name']} (millimetres, Z up)"]
    offset = 1   # OBJ indices start at 1 and run across all objects
    for part in model["parts"]:
        positions = np.array(part["positions"]).reshape(-1, 3)
        normals = np.array(part["normals"]).reshape(-1, 3)
        indices = np.array(part["indices"]).reshape(-1, 3)
        lines.append(f"o {part['id']}")
        lines.extend(f"v {x:.2f} {y:.2f} {z:.2f}" for x, y, z in positions)
        lines.extend(f"vn {x:.5f} {y:.5f} {z:.5f}" for x, y, z in normals)
        for face_index, face in enumerate(part["faces"]):
            lines.append(f"g {face['id']}")
            for tri, owner in zip(indices, part["tri_face"]):
                if owner == face_index:
                    a, b, c = (int(i) + offset for i in tri)
                    lines.append(f"f {a}//{a} {b}//{b} {c}//{c}")
        offset += len(positions)
    return "\n".join(lines) + "\n"
