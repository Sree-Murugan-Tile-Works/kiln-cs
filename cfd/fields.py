"""Read the ASCII legacy-VTK plane files that `foamPostProcess cutPlaneSurface` writes, and plot helpers for them.

Dev-machine only. A plane is a triangulated surface: points (n, 3) in metres, polygons (triangles or quads) and point data for
each sampled field (scalars as (n,), vectors as (n, 3)); the data comes in a legacy `FIELD` block.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np


@dataclass
class Plane:
    points: np.ndarray
    polygons: list
    data: dict = field(default_factory=dict)

    def triangles(self) -> np.ndarray:
        """All polygons split into triangles (fan from the first vertex)."""
        tris = []
        for poly in self.polygons:
            tris += [(poly[0], poly[i], poly[i + 1]) for i in range(1, len(poly) - 1)]
        return np.array(tris, dtype=int)

    def coords(self, axes: tuple) -> np.ndarray:
        """(n, 2) coordinates of the points along two axes, e.g. (1, 0) for y along the horizontal and x up."""
        return self.points[:, list(axes)]


def read_vtk(path: Path) -> Plane:
    """Parse a legacy ASCII POLYDATA file as `foamPostProcess` writes it: POINTS, POLYGONS and a POINT_DATA FIELD block."""
    tokens = Path(path).read_text(encoding="ascii", errors="replace").split()
    plane = Plane(np.zeros((0, 3)), [])
    i, n = 0, len(tokens)
    while i < n:
        word = tokens[i]
        if word == "POINTS":
            count = int(tokens[i + 1])
            plane.points = np.array(tokens[i + 3:i + 3 + 3 * count], dtype=float).reshape(count, 3)
            i += 3 + 3 * count
        elif word == "POLYGONS":
            polygons, size = int(tokens[i + 1]), int(tokens[i + 2])
            flat = np.array(tokens[i + 3:i + 3 + size], dtype=int)
            pos = 0
            for _ in range(polygons):
                k = flat[pos]
                plane.polygons.append(flat[pos + 1:pos + 1 + k].tolist())
                pos += k + 1
            i += 3 + size
        elif word == "FIELD":
            # "FIELD attributes N", then N arrays, each "name components tuples type" followed by components * tuples numbers
            arrays = int(tokens[i + 2])
            i += 3
            for _ in range(arrays):
                name, components, tuples = tokens[i], int(tokens[i + 1]), int(tokens[i + 2])
                values = np.array(tokens[i + 4:i + 4 + components * tuples], dtype=float)
                plane.data[name] = values if components == 1 else values.reshape(tuples, components)
                i += 4 + components * tuples
        else:
            i += 1
    if not len(plane.points) or not plane.polygons:
        raise ValueError(f"{path}: no surface found")
    return plane


def speed(plane: Plane) -> np.ndarray:
    return np.linalg.norm(plane.data["U"], axis=1)
