"""Build triangle meshes, named faces and dimension lines from the spec parts.

Every part is built in a local frame (u, v across the section, w along the part, w = 0 at the start
face) and mapped to world millimetres. Faces are named so that a click in the viewer, a chat message
and the Fusion export all mean the same face:

* round_tube: `outer`, `inner` (only if hollow), `end_start`, `end_end`
* rect_tube:  `outer_+x` ... `outer_-z` (the four sides, named by world direction), `inner_...`
  (only if hollow), `end_start`, `end_end`
* arch_tube:  `outer_-z` (underside of the floor), `outer_<side>` for the two vertical sides (named by world
  direction, for example `outer_+x`), `outer_arch`, and the same four `inner_...`, plus `end_start`, `end_end`
"""
from __future__ import annotations

import math

import numpy as np

from .edges import build_edges
from .spec import AXES, Opening, Part, Spec

ROUND_SEGMENTS = 72
PLANAR_TOLERANCE = 1e-6
WORLD_AXIS_NAMES = {(1, 0, 0): "x", (0, 1, 0): "y", (0, 0, 1): "z"}


def _unit(v) -> np.ndarray:
    v = np.asarray(v, dtype=float)
    n = np.linalg.norm(v)
    return v / n if n else v


def _direction_name(vec) -> str:
    """'+x', '-z' ... for a unit vector along a world axis."""
    v = tuple(int(round(c)) for c in vec)
    sign = "+" if sum(v) > 0 else "-"
    return sign + WORLD_AXIS_NAMES[tuple(abs(c) for c in v)]


class _Frame:
    """Maps local (u, v, w) points and directions of one part to world coordinates."""

    def __init__(self, part: Part):
        axis, u, v = (np.array(a, dtype=float) for a in AXES[part.axis])
        self.origin = np.array(part.origin, dtype=float)
        self.axis, self.u, self.v = axis, u, v

    def point(self, local) -> np.ndarray:
        local = np.asarray(local, dtype=float)
        return self.origin + local[..., 0:1] * self.u + local[..., 1:2] * self.v + local[..., 2:3] * self.axis

    def to_local(self, world) -> np.ndarray:
        rel = np.asarray(world, dtype=float) - self.origin
        return np.stack([rel @ self.u, rel @ self.v, rel @ self.axis], axis=-1)

    def vector_to_local(self, world) -> np.ndarray:
        world = np.asarray(world, dtype=float)
        return np.array([world @ self.u, world @ self.v, world @ self.axis])

    def vector(self, local) -> np.ndarray:
        local = np.asarray(local, dtype=float)
        return local[..., 0:1] * self.u + local[..., 1:2] * self.v + local[..., 2:3] * self.axis


class _MeshBuilder:
    """Collects triangles per named face; triangles are wound to face along the expected normal."""

    def __init__(self, frame: _Frame):
        self.frame = frame
        self.positions: list[np.ndarray] = []
        self.normals: list[np.ndarray] = []
        self.indices: list[list[int]] = []
        self.tri_face: list[int] = []
        self.face_names: list[str] = []
        self._count = 0

    def _face_index(self, name: str) -> int:
        if name not in self.face_names:
            self.face_names.append(name)
        return self.face_names.index(name)

    def add_surface(self, face: str, local_pts, local_normals, triangles):
        """Add vertices (local coords) with per-vertex normals and triangles (index triples)."""
        pts = self.frame.point(np.asarray(local_pts, dtype=float))
        nrm = self.frame.vector(np.asarray(local_normals, dtype=float))
        nrm = nrm / np.linalg.norm(nrm, axis=1, keepdims=True)
        base, fidx = self._count, self._face_index(face)
        for a, b, c in triangles:
            geometric = np.cross(pts[b] - pts[a], pts[c] - pts[a])
            if np.dot(geometric, nrm[a] + nrm[b] + nrm[c]) < 0:  # wound the wrong way: flip
                b, c = c, b
            self.indices.append([base + a, base + b, base + c])
            self.tri_face.append(fidx)
        self.positions.append(pts)
        self.normals.append(nrm)
        self._count += len(pts)

    def add_polygon(self, face: str, local_pts, local_normal):
        """A flat convex polygon: one normal for all its vertices, triangulated as a fan."""
        n = len(local_pts)
        normals = [local_normal] * n
        self.add_surface(face, local_pts, normals, [(0, i, i + 1) for i in range(1, n - 1)])

    def add_world_polygon(self, face: str, world_pts, world_normal):
        """Like add_polygon, but with points and normal given in world millimetres."""
        self.add_polygon(face, self.frame.to_local(world_pts), self.frame.vector_to_local(world_normal))

    def finish(self):
        positions = np.vstack(self.positions)
        normals = np.vstack(self.normals)
        return positions, normals, np.array(self.indices, dtype=int), np.array(self.tri_face, dtype=int)


def _rect_corners(a: float, b: float, w: float) -> list[tuple[float, float, float]]:
    """Corners of a rectangle of full size a x b at depth w, counter-clockwise in (u, v)."""
    return [(a / 2, -b / 2, w), (a / 2, b / 2, w), (-a / 2, b / 2, w), (-a / 2, -b / 2, w)]


class _Hole:
    """The numbers of one opening in a vertical wall, and the faces and dimension lines it makes.

    Coordinates: `s` along the wall (from the part's centre line, direction `t`), `r` out through the wall
    (direction `d`, 0 at the part's centre line), `z` world height. Everything in mm."""

    def __init__(self, part: Part, opening: Opening, floor_z: float, frame: _Frame):
        self.opening, self.frame, self.floor_z = opening, frame, floor_z
        self.d = np.array({"+x": (1, 0, 0), "-x": (-1, 0, 0), "+y": (0, 1, 0), "-y": (0, -1, 0)}[opening.wall], float)
        self.t = np.array((0, 1, 0) if opening.wall in ("+x", "-x") else (1, 0, 0), float)
        inside_x, inside_y = (abs(frame.u[k]) * part.inside_size[0] + abs(frame.v[k]) * part.inside_size[1] for k in (0, 1))
        outside_x, outside_y = (abs(frame.u[k]) * part.size[0] + abs(frame.v[k]) * part.size[1] for k in (0, 1))
        across_d, along_t = (inside_x, inside_y) if opening.wall in ("+x", "-x") else (inside_y, inside_x)
        self.r_in = across_d / 2
        self.r_out = self.r_in + part.wall
        self.e_in = along_t / 2                                    # half width of the inside wall face
        self.e_out = (outside_y if opening.wall in ("+x", "-x") else outside_x) / 2
        z_start, z_end = frame.origin[2], frame.origin[2] + frame.axis[2] * part.length
        self.z_low, self.z_high = min(z_start, z_end), max(z_start, z_end)
        self.bottom_face = "end_start" if z_start < z_end else "end_end"
        self.s0 = opening.center - opening.width / 2
        self.s1 = opening.center + opening.width / 2
        self.z_bottom = max(floor_z + opening.bottom, self.z_low)
        self.notch = self.z_bottom <= self.z_low + 1e-6            # the hole reaches the bottom end
        self.z_top_in = floor_z + opening.height_inner
        self.z_top_out = floor_z + opening.height_outer
        if min(self.z_top_in, self.z_top_out) <= self.z_bottom:
            raise ValueError(f"opening '{opening.id}' lies below the bottom of '{part.id}'")

    @property
    def depth(self) -> float:
        return self.r_out - self.r_in

    @property
    def draft_deg(self) -> float:
        return math.degrees(math.atan2(self.opening.height_inner - self.opening.height_outer, self.depth))

    def p(self, s: float, r: float, z: float) -> np.ndarray:
        xy = self.frame.origin[:2] + s * self.t[:2] + r * self.d[:2]
        return np.array([xy[0], xy[1], z])

    def cuts_end(self, face: str) -> bool:
        """True if the end face's ring segment under this hole's wall has the notch cut out."""
        return self.notch and face == self.bottom_face

    def _rects(self, r: float, e: float, z_top: float):
        """The wall face at depth r (half width e) minus the hole, as rectangles (s0, s1, z0, z1)."""
        pieces = [(-e, self.s0, self.z_low, self.z_high), (self.s1, e, self.z_low, self.z_high),
                  (self.s0, self.s1, z_top, self.z_high)]
        if not self.notch:
            pieces.append((self.s0, self.s1, self.z_low, self.z_bottom))
        return pieces

    def add_wall_faces(self, builder: _MeshBuilder):
        """Outer and inner wall faces with the hole cut out, plus the faces of the passage."""
        name = self.opening.wall
        for face, r, e, z_top, normal in ((f"outer_{name}", self.r_out, self.e_out, self.z_top_out, self.d),
                                          (f"inner_{name}", self.r_in, self.e_in, self.z_top_in, -self.d)):
            for s0, s1, z0, z1 in self._rects(r, e, z_top):
                builder.add_world_polygon(face, [self.p(s0, r, z0), self.p(s1, r, z0), self.p(s1, r, z1), self.p(s0, r, z1)], normal)
        oid = self.opening.id
        z_b = self.z_bottom
        left = [self.p(self.s0, self.r_in, z_b), self.p(self.s0, self.r_out, z_b),
                self.p(self.s0, self.r_out, self.z_top_out), self.p(self.s0, self.r_in, self.z_top_in)]
        right = [self.p(self.s1, self.r_in, z_b), self.p(self.s1, self.r_out, z_b),
                 self.p(self.s1, self.r_out, self.z_top_out), self.p(self.s1, self.r_in, self.z_top_in)]
        builder.add_world_polygon(f"opening_{oid}_left", left, self.t)
        builder.add_world_polygon(f"opening_{oid}_right", right, -self.t)
        top = [self.p(self.s0, self.r_in, self.z_top_in), self.p(self.s1, self.r_in, self.z_top_in),
               self.p(self.s1, self.r_out, self.z_top_out), self.p(self.s0, self.r_out, self.z_top_out)]
        slope = np.cross(top[1] - top[0], top[3] - top[0])
        builder.add_world_polygon(f"opening_{oid}_top", top, slope if slope[2] < 0 else -slope)   # faces down into the hole
        if not self.notch:
            bottom = [self.p(self.s0, self.r_in, z_b), self.p(self.s1, self.r_in, z_b),
                      self.p(self.s1, self.r_out, z_b), self.p(self.s0, self.r_out, z_b)]
            builder.add_world_polygon(f"opening_{oid}_bottom", bottom, (0, 0, 1))

    def add_end_pieces(self, builder: _MeshBuilder, face: str):
        """The end-face segment under the wall, with the notch cut out (two pieces)."""
        normal = -self.frame.axis if face == "end_start" else self.frame.axis
        z = self.z_low
        left = [self.p(-self.e_out, self.r_out, z), self.p(self.s0, self.r_out, z),
                self.p(self.s0, self.r_in, z), self.p(-self.e_in, self.r_in, z)]
        right = [self.p(self.s1, self.r_out, z), self.p(self.e_out, self.r_out, z),
                 self.p(self.e_in, self.r_in, z), self.p(self.s1, self.r_in, z)]
        builder.add_world_polygon(face, left, normal)
        builder.add_world_polygon(face, right, normal)

    def dimension_lines(self) -> list[dict]:
        """Width (across the inside face), height at the inside and outside face (from the floor) and depth."""
        o = self.opening
        mid = o.center
        inset = 15.0   # keep the lines just clear of the surface they describe
        specs = [
            ("width", "opening W", o.width, self.p(self.s0, self.r_in - inset, self.z_top_in), self.p(self.s1, self.r_in - inset, self.z_top_in)),
            ("height_inner", "opening H (inside face)", o.height_inner,
             self.p(mid, self.r_in - inset, self.floor_z), self.p(mid, self.r_in - inset, self.z_top_in)),
            ("height_outer", "opening H (outside face)", o.height_outer,
             self.p(mid, self.r_out + inset, self.floor_z), self.p(mid, self.r_out + inset, self.z_top_out)),
            ("depth", "opening depth", self.depth, self.p(self.s0, self.r_in, self.z_top_in + inset), self.p(self.s0, self.r_out, self.z_top_out + inset)),
        ]
        return [{"id": f"{o.part}/{o.id}_{key}", "label": label, "value": round(value, 2),
                 "p0": [round(float(x), 2) for x in a], "p1": [round(float(x), 2) for x in b]}
                for key, label, value, a, b in specs]

    def table_rows(self) -> list[tuple[str, float]]:
        o = self.opening
        return [(f"opening {o.id} W", o.width), (f"opening {o.id} H inside face", o.height_inner),
                (f"opening {o.id} H outside face", o.height_outer), (f"opening {o.id} depth", float(round(self.depth, 2))),
                (f"opening {o.id} draft (deg)", round(self.draft_deg, 2))]

    def summary(self) -> dict:
        o = self.opening
        return {"id": o.id, "wall": o.wall, "width": o.width, "center": o.center, "bottom": o.bottom,
                "height_inner": o.height_inner, "height_outer": o.height_outer,
                "depth": float(round(self.depth, 2)), "draft_deg": float(round(self.draft_deg, 2)), "note": o.note}


def _build_rect(part: Part, builder: _MeshBuilder, frame: _Frame, holes: dict[str, _Hole] | None = None):
    a0, b0 = part.size
    a1, b1 = part.size_end
    wall, length = part.wall, part.length
    hollow = wall > 0
    holes = holes or {}
    # Side directions in local (u, v), with the world name of each side.
    sides = [((1, 0), frame.u), ((0, 1), frame.v), ((-1, 0), -frame.u), ((0, -1), -frame.v)]
    outer0, outer1 = _rect_corners(a0, b0, 0), _rect_corners(a1, b1, length)
    inner0 = _rect_corners(a0 - 2 * wall, b0 - 2 * wall, 0)
    inner1 = _rect_corners(a1 - 2 * wall, b1 - 2 * wall, length)
    # corner i and i+1 bound side i: (+u), (+v), (-u), (-v)
    for i, ((du, dv), world_dir) in enumerate(sides):
        name = _direction_name(world_dir)
        j = (i + 1) % 4
        if name in holes:
            holes[name].add_wall_faces(builder)
            continue
        builder.add_polygon(f"outer_{name}", [outer0[i], outer0[j], outer1[j], outer1[i]], (du, dv, 0))
        if hollow:
            builder.add_polygon(f"inner_{name}", [inner0[i], inner0[j], inner1[j], inner1[i]], (-du, -dv, 0))
    for face, outer, inner, w, normal in (("end_start", outer0, inner0, 0, (0, 0, -1)),
                                          ("end_end", outer1, inner1, length, (0, 0, 1))):
        if hollow:
            for i in range(4):
                j = (i + 1) % 4
                side_name = _direction_name(sides[i][1])
                if side_name in holes and holes[side_name].cuts_end(face):
                    holes[side_name].add_end_pieces(builder, face)
                    continue
                builder.add_polygon(face, [outer[i], outer[j], inner[j], inner[i]], normal)
        else:
            builder.add_polygon(face, outer, normal)


class _Arch:
    """The cross-section of an arch_tube and its mapping to the world.

    Section coordinates: `a` across the tunnel (toward `across`, which is axis x up: to the right when looking
    along the axis), `z` up, both from the centre of the start face at the inside floor level. The inside is
    a rectangle `width` wide with a half-circle on top: straight sides up to `spring`, then the arch."""
    SEGMENTS = 36

    def __init__(self, part: Part, frame: _Frame):
        self.frame = frame
        self.up = np.array([0.0, 0.0, 1.0])
        self.across = np.cross(frame.axis, self.up)
        self.width, self.height = part.inside_size
        self.wall, self.length = part.wall, part.length
        self.cap_start = part.wall if part.closed_start else 0.0      # thickness of the solid end walls, 0 = open
        self.cap_end = part.wall if part.closed_end else 0.0
        self.spring = self.height - self.width / 2          # height where the sides end and the arch starts
        self.side_names = (_direction_name(self.across), _direction_name(-self.across))

    def world(self, a: float, z: float, w: float) -> np.ndarray:
        return self.frame.origin + a * self.across + z * self.up + w * self.frame.axis

    def outline(self, offset: float, angles=None) -> list[tuple[float, float]]:
        """The section outline, `offset` mm outside the inside surface (0 = inside, wall = outside), counter-
        clockwise seen along -axis: bottom left, bottom right, up the right side, over the arch (one point per
        angle, right to left; SEGMENTS + 1 evenly spaced angles unless `angles` is given). The last point is the
        top of the left side; the left side closes the loop."""
        half, floor = self.width / 2 + offset, -offset
        if angles is None:
            angles = np.linspace(0.0, math.pi, self.SEGMENTS + 1)
        return [(-half, floor), (half, floor)] + [(half * math.cos(t), self.spring + half * math.sin(t)) for t in angles]

    def normal(self, point: tuple[float, float], offset: float) -> np.ndarray:
        """Outward unit normal of the arch surface at an outline point (world direction)."""
        a, z = point
        radial = np.array([a, z - self.spring])
        radial = radial / np.linalg.norm(radial)
        return radial[0] * self.across + radial[1] * self.up


class _ArchHole:
    """A rectangular hole through one side of an arch_tube, cut straight through the wall (and, when it is
    taller than the straight side, through the arch above it) from the centre plane outward.

    Section coordinates as in `_Arch`: `r` is the distance from the centre line toward the hole's side, `z`
    the height above the inside floor; `w` is the distance from the start face along the tunnel."""

    def __init__(self, part: Part, opening: Opening, floor_z: float, frame: _Frame):
        self.opening, self.arch = opening, _Arch(part, frame)
        arch = self.arch
        self.side = 1 if opening.wall == arch.side_names[0] else -1
        self.w0 = opening.center - opening.width / 2
        self.w1 = opening.center + opening.width / 2
        self.z_bottom = floor_z + opening.bottom - frame.origin[2]
        self.z_top = floor_z + opening.height_inner - frame.origin[2]
        if opening.wall not in arch.side_names:
            raise ValueError(f"opening '{opening.id}': '{part.id}' has no {opening.wall} side")
        if not (0 <= self.z_bottom < arch.spring) or not (self.z_bottom < self.z_top < arch.height):
            raise ValueError(f"opening '{opening.id}': from {self.z_bottom} to {self.z_top} mm above the inside floor must lie in the "
                             f"straight side (below {arch.spring}) and end below the top of the arch ({arch.height})")
        if not (arch.cap_start < self.w0 and self.w1 < arch.length - arch.cap_end):
            raise ValueError(f"opening '{opening.id}': the hole (from {self.w0} to {self.w1} mm) must lie inside the {arch.length} mm length, "
                             f"clear of the closed ends")

    @property
    def half(self) -> float:
        return self.arch.width / 2

    @property
    def depth(self) -> float:
        return self.arch.wall

    def radius_at(self, offset: float, z: float) -> float:
        """Distance from the centre line of the inner (offset 0) or outer (offset = wall) surface at height z."""
        radius = self.half + offset
        return radius if z <= self.arch.spring else math.sqrt(max(radius ** 2 - (z - self.arch.spring) ** 2, 0.0))

    def arch_angle(self, offset: float) -> float | None:
        """Angle (from the hole's side, up toward the crown) where the hole's top meets that arch surface, or
        None when the hole stays within the straight side."""
        if self.z_top <= self.arch.spring + 1e-9:
            return None
        return math.asin((self.z_top - self.arch.spring) / (self.half + offset))

    def _boundary(self, offset: float) -> list[tuple[float, float]]:
        """(r, z) points of one surface of the removed wall, from the hole's bottom up to its top."""
        arch, radius = self.arch, self.half + offset
        pts = [(radius, self.z_bottom)]
        if self.z_top <= arch.spring:
            return pts + [(radius, self.z_top)]
        phi_top = self.arch_angle(offset)
        pts.append((radius, arch.spring))
        angles = [t if self.side == 1 else math.pi - t for t in _merge_angles(arch, [self])]
        for phi in sorted(set(round(a, 9) for a in angles)):
            if 1e-9 < phi < phi_top - 1e-9:
                pts.append((radius * math.cos(phi), arch.spring + radius * math.sin(phi)))
        return pts + [(radius * math.cos(phi_top), arch.spring + radius * math.sin(phi_top))]

    def world(self, r: float, z: float, w: float) -> np.ndarray:
        return self.arch.world(self.side * r, z, w)

    def add_faces(self, builder: _MeshBuilder):
        arch, oid = self.arch, self.opening.id
        outer, inner = self._boundary(arch.wall), self._boundary(0.0)
        for name, w, normal in ((f"opening_{oid}_left", self.w0, arch.frame.axis), (f"opening_{oid}_right", self.w1, -arch.frame.axis)):
            pts = [self.world(r, z, w) for r, z in outer + inner]
            tris, i, j = [], 0, 0
            while i < len(outer) - 1 or j < len(inner) - 1:
                advance_outer = j == len(inner) - 1 or (i < len(outer) - 1 and outer[i + 1][1] <= inner[j + 1][1])
                if advance_outer:
                    tris.append((i, i + 1, len(outer) + j))
                    i += 1
                else:
                    tris.append((len(outer) + j, len(outer) + j + 1, i))
                    j += 1
            local = builder.frame.to_local(np.array(pts))
            builder.add_surface(name, local, np.tile(builder.frame.vector_to_local(normal), (len(pts), 1)), tris)
        for name, z, normal in ((f"opening_{oid}_top", self.z_top, -arch.up), (f"opening_{oid}_bottom", self.z_bottom, arch.up)):
            r_in, r_out = self.radius_at(0.0, z), self.radius_at(arch.wall, z)
            builder.add_world_polygon(name, [self.world(r_in, z, self.w0), self.world(r_out, z, self.w0),
                                             self.world(r_out, z, self.w1), self.world(r_in, z, self.w1)], normal)

    def dimension_lines(self) -> list[dict]:
        o, arch = self.opening, self.arch
        reach = self.half + arch.wall + 15.0       # the lines stand just outside the tunnel
        mid = o.center
        specs = [("width", "opening W", o.width, self.world(reach, self.z_top, self.w0), self.world(reach, self.z_top, self.w1)),
                 ("height", "opening H", self.z_top - self.z_bottom, self.world(reach, self.z_bottom, mid), self.world(reach, self.z_top, mid)),
                 ("from_start", "opening from start", self.w0, self.world(reach, self.z_bottom, 0.0), self.world(reach, self.z_bottom, self.w0))]
        return [{"id": f"{o.part}/{o.id}_{key}", "label": label, "value": round(float(value), 2),
                 "p0": [round(float(x), 2) for x in a], "p1": [round(float(x), 2) for x in b]}
                for key, label, value, a, b in specs]

    def table_rows(self) -> list[tuple[str, float]]:
        o = self.opening
        return [(f"opening {o.id} W", o.width), (f"opening {o.id} H", round(self.z_top - self.z_bottom, 2)),
                (f"opening {o.id} from start", round(self.w0, 2)), (f"opening {o.id} depth", float(round(self.depth, 2)))]

    def summary(self) -> dict:
        o = self.opening
        return {"id": o.id, "wall": o.wall, "width": o.width, "center": o.center, "bottom": o.bottom,
                "height_inner": o.height_inner, "height_outer": o.height_outer,
                "depth": float(round(self.depth, 2)), "draft_deg": 0.0, "note": o.note}

    def cutter(self) -> dict:
        """The hole as a prism for CAD: a rectangle in the plane across the tunnel through the hole's centre,
        from the centre line out past the outside surface, cut symmetrically `width` along the tunnel."""
        r_far = self.half + self.arch.wall + 10.0
        profile = [self.world(0.0, self.z_bottom, self.opening.center), self.world(r_far, self.z_bottom, self.opening.center),
                   self.world(r_far, self.z_top, self.opening.center), self.world(0.0, self.z_top, self.opening.center)]
        return {"id": self.opening.id, "profile_mm": [[round(float(x), 4) for x in q] for q in profile],
                "t": [float(x) for x in self.arch.frame.axis], "width_mm": self.opening.width}


def _make_hole(part: Part, opening: Opening, floor_z: float, frame: _Frame):
    """The geometry of one opening: a wall hole in a rect_tube, a side hole in an arch_tube."""
    if part.kind == "arch_tube":
        return _ArchHole(part, opening, floor_z, frame)
    return _Hole(part, opening, floor_z, frame)


def _merge_angles(arch: "_Arch", holes: list["_ArchHole"]) -> list[float]:
    """The arch's angles (0 = right side, pi = left side): evenly spaced, plus the angle where each hole's top
    meets the inner and the outer arch surface (and their mirrors), so every cut ends on a vertex. The inner
    and outer surfaces share the list, so the end faces can join them point by point."""
    angles = list(np.linspace(0.0, math.pi, arch.SEGMENTS + 1))
    for hole in holes:
        for offset in (0.0, arch.wall):
            phi = hole.arch_angle(offset)
            if phi is not None:
                angles += [phi, math.pi - phi]
    merged: list[float] = []
    for t in sorted(angles):
        if not merged or t - merged[-1] > 1e-9:
            merged.append(t)
    return merged


def _build_arch(part: Part, builder: _MeshBuilder, frame: _Frame, holes: list["_ArchHole"] | None = None):
    holes = holes or []
    arch = _Arch(part, frame)
    right, left = arch.side_names
    hole_ends = [w for h in holes for w in (h.w0, h.w1)]
    breaks = sorted({0.0, arch.length, *hole_ends})
    inner_from, inner_to = arch.cap_start, arch.length - arch.cap_end      # the inside surfaces stop at the end caps
    inner_breaks = sorted({inner_from, inner_to, *hole_ends})
    angles = _merge_angles(arch, holes)
    for kind, sign, offset in (("outer", 1.0, arch.wall), ("inner", -1.0, 0.0)):
        outline = arch.outline(offset, angles)
        half, floor = arch.width / 2 + offset, -offset
        a0, z0 = outline[0]
        a1, z1 = outline[1]
        w_from, w_to = (0.0, arch.length) if kind == "outer" else (inner_from, inner_to)
        builder.add_world_polygon(f"{kind}_-z", [arch.world(a0, z0, w_from), arch.world(a1, z1, w_from), arch.world(a1, z1, w_to), arch.world(a0, z0, w_to)], -sign * arch.up)
        for wa, wb in zip(*(lambda b: (b, b[1:]))(breaks if kind == "outer" else inner_breaks)):
            covering = {h.side: h for h in holes if h.w0 <= wa + 1e-9 and wb <= h.w1 + 1e-9}
            for side_sign, name, normal in ((1, f"{kind}_{right}", sign * arch.across), (-1, f"{kind}_{left}", -sign * arch.across)):
                z_low, z_high = floor, arch.spring
                pieces = [(z_low, z_high)]
                hole = covering.get(side_sign)
                if hole is not None:
                    pieces = [(z_low, max(z_low, hole.z_bottom)), (min(z_high, hole.z_top), z_high)]
                for za, zb in pieces:
                    if zb - za > 1e-9:
                        a = side_sign * half
                        builder.add_world_polygon(name, [arch.world(a, za, wa), arch.world(a, zb, wa), arch.world(a, zb, wb), arch.world(a, za, wb)], normal)
            # the arch surface: all angles, or those above a hole that reaches into the arch
            first, last = 0, len(angles) - 1
            for side_sign, hole in covering.items():
                phi = hole.arch_angle(offset)
                if phi is None:
                    continue
                if side_sign == 1:
                    first = max(first, min(range(len(angles)), key=lambda i: abs(angles[i] - phi)))
                else:
                    last = min(last, min(range(len(angles)), key=lambda i: abs(angles[i] - (math.pi - phi))))
            pts, normals = [], []
            for point in outline[2 + first: 2 + last + 1]:
                n = sign * arch.normal(point, offset)
                for w in (wa, wb):
                    pts.append(frame.to_local(arch.world(*point, w)))
                    normals.append(frame.vector_to_local(n))
            tris = []
            for k in range(last - first):
                a, b = 2 * k, 2 * k + 2
                tris += [(a, a + 1, b), (a + 1, b + 1, b)]
            if tris:
                builder.add_surface(f"{kind}_arch", pts, normals, tris)
    outer, inner = arch.outline(arch.wall, angles), arch.outline(0.0, angles)
    count = len(outer)
    for face, w, normal, cap in (("end_start", 0.0, -frame.axis, arch.cap_start), ("end_end", arch.length, frame.axis, arch.cap_end)):
        if cap:       # closed: the whole outline is one face, and the cap's inside face looks into the tunnel
            builder.add_world_polygon(face, [arch.world(*pt, w) for pt in outer], normal)
            builder.add_world_polygon("cap_" + face[4:], [arch.world(*pt, w - normal @ frame.axis * cap) for pt in inner], -normal)
            continue
        for i in range(count):
            j = (i + 1) % count
            quad = [arch.world(*outer[i], w), arch.world(*outer[j], w), arch.world(*inner[j], w), arch.world(*inner[i], w)]
            builder.add_world_polygon(face, quad, normal)
    for hole in holes:
        hole.add_faces(builder)


def arch_segments(part: Part) -> dict[str, list[dict]]:
    """The inner and outer outline of an arch_tube's start face as exact segments, in world mm, for CAD export:
    bottom line, right side, a three-point arc over the top, left side. Keys: "inner", "outer"."""
    arch = _Arch(part, _Frame(part))
    out = {}
    for key, offset in (("inner", 0.0), ("outer", part.wall)):
        half, floor = arch.width / 2 + offset, -offset

        def p(a, z):
            return [round(float(x), 4) for x in arch.world(a, z, 0.0)]

        out[key] = [{"type": "line", "p0": p(-half, floor), "p1": p(half, floor)},
                    {"type": "line", "p0": p(half, floor), "p1": p(half, arch.spring)},
                    {"type": "arc", "p0": p(half, arch.spring), "mid": p(0.0, arch.spring + half), "p1": p(-half, arch.spring)},
                    {"type": "line", "p0": p(-half, arch.spring), "p1": p(-half, floor)}]
    return out


def _arch_dimensions(part: Part, frame: _Frame) -> list[dict]:
    arch = _Arch(part, frame)
    reach = arch.width / 2 + arch.wall + 150          # the length line stands clear of the right side

    def line(key, label, value, p0, p1):
        return {"id": f"{part.id}/{key}", "label": label, "value": round(float(value), 2),
                "p0": [round(float(x), 2) for x in p0], "p1": [round(float(x), 2) for x in p1]}

    return [line("length", "L", part.length, arch.world(reach, 0, 0), arch.world(reach, 0, part.length)),
            line("width", "W (in)", arch.width, arch.world(-arch.width / 2, 0, 0), arch.world(arch.width / 2, 0, 0)),
            line("height", "H (in)", arch.height, arch.world(0, 0, 0), arch.world(0, arch.height, 0))]


def _build_round(part: Part, builder: _MeshBuilder):
    r0, r1 = part.od / 2, part.od_end / 2
    wall, length = part.wall, part.length
    hollow = wall > 0
    angles = np.linspace(0, 2 * math.pi, ROUND_SEGMENTS + 1)
    cos, sin = np.cos(angles), np.sin(angles)
    n = len(angles)

    def ring(radius: float, w: float) -> np.ndarray:
        return np.column_stack([radius * cos, radius * sin, np.full(n, w)])

    def wall_surface(face: str, radius0: float, radius1: float, outward: bool):
        pts = np.vstack([ring(radius0, 0), ring(radius1, length)])
        slope = (radius0 - radius1) / length
        sign = 1 if outward else -1
        radial = np.column_stack([sign * cos, sign * sin, np.full(n, sign * slope)])
        tris = []
        for i in range(n - 1):
            tris += [(i, i + 1, n + i), (i + 1, n + i + 1, n + i)]
        builder.add_surface(face, pts, np.vstack([radial, radial]), tris)

    wall_surface("outer", r0, r1, outward=True)
    if hollow:
        wall_surface("inner", r0 - wall, r1 - wall, outward=False)
    for face, radius, w, nz in (("end_start", r0, 0, -1), ("end_end", r1, length, 1)):
        if hollow:
            pts = np.vstack([ring(radius, w), ring(radius - wall, w)])
            tris = []
            for i in range(n - 1):
                tris += [(i, i + 1, n + i), (i + 1, n + i + 1, n + i)]
        else:
            pts = np.vstack([[(0.0, 0.0, w)], ring(radius, w)])
            tris = [(0, i + 1, i + 2) for i in range(n - 1)]
        builder.add_surface(face, pts, np.tile([0, 0, nz], (len(pts), 1)), tris)


def _face_info(part_id: str, name: str, positions, indices) -> dict:
    """Area, centroid, mean normal and (if flat) the sketch plane of one face."""
    a, b, c = (positions[indices[:, k]] for k in range(3))
    cross = np.cross(b - a, c - a)
    areas = np.linalg.norm(cross, axis=1) / 2
    area = float(areas.sum())
    centroid = ((a + b + c) / 3 * areas[:, None]).sum(axis=0) / area
    unit = cross / np.linalg.norm(cross, axis=1, keepdims=True)
    normal = _unit((unit * areas[:, None]).sum(axis=0))
    planar = bool(np.all(unit @ normal > 1 - PLANAR_TOLERANCE))
    info = {"id": f"{part_id}/{name}", "name": name, "area_mm2": round(area, 1),
            "centroid": [round(float(x), 2) for x in centroid], "planar": planar, "plane": None}
    if planar:
        up = np.array([0.0, 0.0, 1.0]) if abs(normal[2]) < 0.9 else np.array([0.0, 1.0, 0.0])
        v = _unit(up - np.dot(up, normal) * normal)
        u = _unit(np.cross(v, normal))
        info["plane"] = {"origin": info["centroid"], "normal": [round(float(x), 6) for x in normal],
                         "u": [round(float(x), 6) for x in u], "v": [round(float(x), 6) for x in v]}
    return info


def part_dimensions(part: Part) -> list[dict]:
    """Dimension lines for the viewer: id, label, value (mm) and two world end points.

    The cross-section sizes are the INSIDE sizes (the clear opening), which is what the owner works
    with; for a solid part the inside is the whole section. The outside sizes are in `dimension_table`."""
    frame = _Frame(part)
    if part.kind == "arch_tube":
        return _arch_dimensions(part, frame)
    hollow = part.wall > 0
    if part.kind == "round_tube":
        half_u = half_v = max(part.od, part.od_end) / 2
    else:
        half_u, half_v = max(part.size[0], part.size_end[0]) / 2, max(part.size[1], part.size_end[1]) / 2
    offset = max(half_u, half_v) * 1.15
    suffix = " (in)" if hollow else ""

    def line(key: str, label: str, value: float, p0, p1) -> dict:
        return {"id": f"{part.id}/{key}", "label": label, "value": round(value, 2),
                "p0": [round(float(x), 2) for x in frame.point(p0)],
                "p1": [round(float(x), 2) for x in frame.point(p1)]}

    dims = [line("length", "L", part.length, (offset, 0, 0), (offset, 0, part.length))]
    if part.kind == "round_tube":
        name = "ID" if hollow else "OD"
        d0, d1 = part.inside_od, part.inside_od_end
        dims.append(line("diameter", name, d0, (-d0 / 2, 0, 0), (d0 / 2, 0, 0)))
        if part.od_end != part.od:
            dims.append(line("diameter_end", f"{name} end", d1, (-d1 / 2, 0, part.length), (d1 / 2, 0, part.length)))
    else:
        (a0, b0), (a1, b1) = part.inside_size, part.inside_size_end
        dims.append(line("width", f"W{suffix}", a0, (-a0 / 2, 0, 0), (a0 / 2, 0, 0)))
        dims.append(line("depth", f"D{suffix}", b0, (0, -b0 / 2, 0), (0, b0 / 2, 0)))
        if (a1, b1) != (a0, b0):
            dims.append(line("width_end", f"W{suffix} end", a1, (-a1 / 2, 0, part.length), (a1 / 2, 0, part.length)))
            dims.append(line("depth_end", f"D{suffix} end", b1, (0, -b1 / 2, part.length), (0, b1 / 2, part.length)))
    return dims


def build_part_mesh(part: Part, openings: tuple[Opening, ...] = (), floor_z: float = 0.0) -> dict:
    """Mesh, faces and dimension lines of one part, as plain lists ready for JSON.
    `openings` are the holes through this part's walls (each is made as faces of its own)."""
    frame = _Frame(part)
    builder = _MeshBuilder(frame)
    holes = [_make_hole(part, o, floor_z, frame) for o in openings]
    if holes and part.kind == "round_tube":
        raise ValueError("openings are only supported in rect_tube and arch_tube parts")
    if part.kind == "round_tube":
        _build_round(part, builder)
    elif part.kind == "arch_tube":
        _build_arch(part, builder, frame, holes)
    else:
        _build_rect(part, builder, frame, {h.opening.wall: h for h in holes})
    positions, normals, indices, tri_face = builder.finish()
    faces = []
    for fi, name in enumerate(builder.face_names):
        mask = tri_face == fi
        faces.append(_face_info(part.id, name, positions, indices[mask]))
    return {
        "id": part.id, "label": part.label, "kind": part.kind, "material": part.material,
        "axis": part.axis, "origin": list(part.origin), "length": part.length, "wall": part.wall,
        "note": part.note,
        "positions": np.round(positions, 2).ravel().tolist(),
        "normals": np.round(normals, 5).ravel().tolist(),
        "indices": indices.ravel().tolist(),
        "tri_face": tri_face.tolist(),
        "faces": faces,
        "edges": build_edges(part.id, positions, indices, tri_face, builder.face_names),
        "dimensions": part_dimensions(part) + [d for h in holes for d in h.dimension_lines()],
        "openings": [h.summary() for h in holes],
        "_bounds": (positions.min(axis=0).tolist(), positions.max(axis=0).tolist()),
    }


def opening_cutter(part: Part, opening: Opening, floor_z: float, margin: float = 10.0) -> dict:
    """The hole as a prism for CAD, in world mm: a four-sided profile in the plane through the hole's centre
    (normal `t`, along the wall), to be cut symmetrically `width` mm. The profile runs `margin` mm past both
    wall faces (and below the bottom end for a notch) so the cut never ends on an existing face."""
    if part.kind == "arch_tube":
        return _ArchHole(part, opening, floor_z, _Frame(part)).cutter()
    hole = _Hole(part, opening, floor_z, _Frame(part))
    r0, r1 = hole.r_in - margin, hole.r_out + margin
    slope = (hole.z_top_out - hole.z_top_in) / hole.depth
    top0 = hole.z_top_in + slope * (r0 - hole.r_in)
    top1 = hole.z_top_in + slope * (r1 - hole.r_in)
    z_bottom = hole.z_bottom - (margin if hole.notch else 0.0)
    profile = [hole.p(opening.center, r0, z_bottom), hole.p(opening.center, r1, z_bottom),
               hole.p(opening.center, r1, top1), hole.p(opening.center, r0, top0)]
    return {"id": opening.id, "profile_mm": [[round(float(x), 4) for x in q] for q in profile],
            "t": [float(x) for x in hole.t], "width_mm": opening.width}


def _openings_of(spec: Spec, part: Part) -> tuple[Opening, ...]:
    return tuple(o for o in spec.openings if o.part == part.id)


def build_model(spec: Spec) -> dict:
    """Everything the viewer needs: materials, all part meshes, the flow centreline and bounds."""
    parts = [build_part_mesh(p, _openings_of(spec, p), spec.floor_z) for p in spec.parts]
    if parts:
        mins = np.min([p["_bounds"][0] for p in parts], axis=0)
        maxs = np.max([p["_bounds"][1] for p in parts], axis=0)
    else:   # an empty model: a zero-size box at the origin
        mins = maxs = np.zeros(3)
    for p in parts:
        del p["_bounds"]
    from .imports import build_imports, import_bounds      # imported here: imports.py uses this module's _Frame
    imports = build_imports(spec)
    extra = import_bounds(imports)
    if extra is not None:
        mins, maxs = (extra[0], extra[1]) if not parts else (np.minimum(mins, extra[0]), np.maximum(maxs, extra[1]))
    return {
        "name": spec.name, "units": spec.units, "materials": spec.materials, "parts": parts, "imports": imports,
        "centerline": [list(pt) for pt in spec.centerline], "floor_z": spec.floor_z,
        "bounds": {"min": mins.round(2).tolist(), "max": maxs.round(2).tolist()},
    }


def dimension_table(spec: Spec) -> list[dict]:
    """Key dimensions as table rows (part, name, value in mm): the inside sizes first, then the wall and,
    for hollow parts, the outside sizes as reference."""
    rows = []
    for p in spec.parts:
        for d in part_dimensions(p):
            rows.append({"part": p.id, "name": d["label"], "value": d["value"]})
        low, high = build_part_mesh(p)["_bounds"]
        rows.append({"part": p.id, "name": "bottom above floor", "value": round(low[2] - spec.floor_z, 2)})
        rows.append({"part": p.id, "name": "top above floor", "value": round(high[2] - spec.floor_z, 2)})
        if p.wall:
            rows.append({"part": p.id, "name": "wall", "value": round(p.wall, 2)})
            if p.kind == "round_tube":
                outer = [("outer OD", p.od)] + ([("outer OD end", p.od_end)] if p.od_end != p.od else [])
            elif p.kind == "arch_tube":
                outer = [("arch R (in)", p.inside_size[0] / 2), ("outer W", p.size[0]), ("outer H", p.size[1])]
            else:
                outer = [("outer W", p.size[0]), ("outer D", p.size[1])]
                if p.size_end != p.size:
                    outer += [("outer W end", p.size_end[0]), ("outer D end", p.size_end[1])]
            rows += [{"part": p.id, "name": name, "value": round(value, 2)} for name, value in outer]
        frame = _Frame(p)
        for opening in _openings_of(spec, p):
            for name, value in _make_hole(p, opening, spec.floor_z, frame).table_rows():
                rows.append({"part": p.id, "name": name, "value": value})
    return rows
