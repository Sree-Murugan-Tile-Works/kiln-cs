"""Find the edges of a part: the lines where two named faces meet.

Works from the mesh, so it is the same for every part kind and for openings. Steps:

1. Every triangle edge is cut at any mesh vertex that lies on it (so faces made of several pieces line up).
2. Per face, an edge piece used by exactly one triangle is on the face's outline; pieces shared by two
   triangles of the same face are inside it and cancel.
3. A piece that lies on the outline of two different faces is an edge between those faces.
4. Connected pieces of one face pair are chained, then split where the line turns sharply, so a
   straight edge is one edge and a circle (or arc) is one edge.

Ids are `<part>/edge:<faceA>~<faceB>` (names sorted); several edges between the same two faces get
`#2`, `#3` ... ordered by position, so they stay stable while the model does not change.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict

import numpy as np

ROUND_TO = 2                    # mm: vertices closer than this are the same point
ON_LINE_TOLERANCE = 0.02        # mm: a vertex this close to a segment lies on it
SHARP_TURN_DEG = 20.0           # a turn larger than this ends a straight/curved run


def _split_points(vertices: np.ndarray, a: int, b: int) -> list[int]:
    """Vertex ids from a to b along the segment, including every vertex that lies on it."""
    start, end = vertices[a], vertices[b]
    direction = end - start
    length = float(np.linalg.norm(direction))
    if length == 0:
        return [a, b]
    unit = direction / length
    rel = vertices - start
    along = rel @ unit
    off = np.linalg.norm(rel - np.outer(along, unit), axis=1)
    on = np.where((off < ON_LINE_TOLERANCE) & (along > ON_LINE_TOLERANCE) & (along < length - ON_LINE_TOLERANCE))[0]
    ordered = sorted(on.tolist(), key=lambda i: along[i])
    return [a, *ordered, b]


def _face_outlines(vertices, triangles, tri_face, face_count, split) -> list[set]:
    outlines = []
    for face in range(face_count):
        counts: Counter = Counter()
        for tri in triangles[tri_face == face]:
            for i in range(3):
                a, b = int(tri[i]), int(tri[(i + 1) % 3])
                if a == b:
                    continue
                chain = split(min(a, b), max(a, b))
                counts.update((min(p, q), max(p, q)) for p, q in zip(chain, chain[1:]))
        outlines.append({seg for seg, n in counts.items() if n % 2 == 1})
    return outlines


def _chains(segments: set) -> list[list[int]]:
    """Connected pieces as ordered vertex lists (closed loops repeat the first vertex at the end).
    A junction of three or more pieces ends a chain."""
    neighbours = defaultdict(list)
    for a, b in segments:
        neighbours[a].append(b)
        neighbours[b].append(a)
    used, chains = set(), []

    def walk(start, nxt):
        chain = [start, nxt]
        used.add(frozenset((start, nxt)))
        while len(neighbours[chain[-1]]) == 2:
            following = [n for n in neighbours[chain[-1]] if frozenset((chain[-1], n)) not in used]
            if not following:
                break
            used.add(frozenset((chain[-1], following[0])))
            chain.append(following[0])
        return chain

    ends = [v for v, n in neighbours.items() if len(n) != 2]
    for start in sorted(ends):
        for nxt in sorted(neighbours[start]):
            if frozenset((start, nxt)) not in used:
                chains.append(walk(start, nxt))
    for start in sorted(neighbours):                      # what is left are closed loops
        for nxt in sorted(neighbours[start]):
            if frozenset((start, nxt)) not in used:
                chains.append(walk(start, nxt))
    return chains


def _turn_deg(p, q, r) -> float:
    u, v = q - p, r - q
    cos = float(np.dot(u, v) / (np.linalg.norm(u) * np.linalg.norm(v)))
    return math.degrees(math.acos(max(-1.0, min(1.0, cos))))


def _runs(points: np.ndarray, closed: bool) -> list[np.ndarray]:
    """Cut a polyline where it turns sharply. Closed loops that never turn sharply stay whole."""
    n = len(points) - (1 if closed else 0)
    sharp = [i for i in range(1, len(points) - 1) if _turn_deg(points[i - 1], points[i], points[i + 1]) > SHARP_TURN_DEG]
    if closed:
        if not sharp and _turn_deg(points[-2], points[0], points[1]) <= SHARP_TURN_DEG:
            return [points]
        corner = _turn_deg(points[-2], points[0], points[1]) > SHARP_TURN_DEG
        cuts = sorted(set(sharp + ([0] if corner else [])))
        if not cuts:
            return [points]
        rotated = np.vstack([points[cuts[0]:n], points[:cuts[0]], points[cuts[0]:cuts[0] + 1]])
        return _runs(rotated, closed=False)
    if not sharp:
        return [points]
    bounds = [0, *sharp, len(points) - 1]
    return [points[a:b + 1] for a, b in zip(bounds, bounds[1:])]


def _describe(points: np.ndarray) -> dict:
    closed = bool(np.allclose(points[0], points[-1])) and len(points) > 3
    length = float(np.linalg.norm(np.diff(points, axis=0), axis=1).sum())
    straight = len(points) == 2 or all(_turn_deg(points[i - 1], points[i], points[i + 1]) < 0.5 for i in range(1, len(points) - 1))
    if closed:   # a polygon with many sides stands for a circle: report the true diameter and circumference
        diameter = 2 * float(np.linalg.norm(points[:-1] - points[:-1].mean(axis=0), axis=1).mean())
        info = {"kind": "circle", "diameter_mm": round(diameter, 2)}
        length = math.pi * diameter
    elif straight:
        info = {"kind": "line"}
    else:
        info = {"kind": "arc"}
    shown = points[[0, -1]] if straight else points
    info.update(length_mm=round(length, 2), p0=[round(float(x), 2) for x in points[0]],
                p1=[round(float(x), 2) for x in points[-1]],
                points=[[round(float(x), 2) for x in p] for p in shown])
    return info


def build_edges(part_id: str, positions: np.ndarray, indices: np.ndarray, tri_face: np.ndarray,
                face_names: list[str]) -> list[dict]:
    """Edges of one part. `positions`/`indices`/`tri_face` are the mesh arrays, `face_names` index tri_face."""
    rounded = np.round(positions, ROUND_TO)
    unique, inverse = np.unique(rounded, axis=0, return_inverse=True)
    triangles = inverse.reshape(-1)[indices]
    cache: dict = {}

    def split(a, b):
        if (a, b) not in cache:
            cache[(a, b)] = _split_points(unique, a, b)
        return cache[(a, b)]

    outlines = _face_outlines(unique, triangles, tri_face, len(face_names), split)
    found = []
    for i in range(len(face_names)):
        for j in range(i + 1, len(face_names)):
            shared = outlines[i] & outlines[j]
            if not shared:
                continue
            names = sorted((face_names[i], face_names[j]))
            for chain in _chains(shared):
                closed = chain[0] == chain[-1]
                for run in _runs(unique[chain], closed):
                    found.append((names, _describe(run)))
    found.sort(key=lambda item: (item[0], [round(float(x), 1) for x in np.mean(item[1]["points"], axis=0)]))
    seen: Counter = Counter()
    edges = []
    for names, info in found:
        base = f"{part_id}/edge:{names[0]}~{names[1]}"
        seen[base] += 1
        edge_id = base if seen[base] == 1 else f"{base}#{seen[base]}"
        edges.append({"id": edge_id, "faces": [f"{part_id}/{n}" for n in names], **info})
    return edges
