"""Load and validate the duct model spec (YAML).

The spec is the single source of truth for the viewer, the face selection and the Fusion 360
export. Coordinates are millimetres, right-handed, Z up.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import yaml

KINDS = ("round_tube", "rect_tube", "arch_tube")

# Axis name -> (unit vector along the part, cross-section axis u, cross-section axis v).
# (u, v, axis) is a cyclic permutation of (x, y, z), so the local frame is right-handed for a "+" axis.
AXES = {
    "+x": ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
    "-x": ((-1, 0, 0), (0, 1, 0), (0, 0, 1)),
    "+y": ((0, 1, 0), (0, 0, 1), (1, 0, 0)),
    "-y": ((0, -1, 0), (0, 0, 1), (1, 0, 0)),
    "+z": ((0, 0, 1), (1, 0, 0), (0, 1, 0)),
    "-z": ((0, 0, -1), (1, 0, 0), (0, 1, 0)),
}

DEFAULT_MATERIALS = {
    "metal": {"label": "Metal (steel)", "color": "#8e9aa7"},
    "brick": {"label": "Brick", "color": "#b2563a"},
}


class SpecError(ValueError):
    """The spec file is missing, unreadable or breaks a rule. The message names the part and field."""


@dataclass(frozen=True)
class Part:
    """One primitive. Sizes are the OUTER size; `wall` 0 means a solid part."""
    id: str
    label: str
    kind: str
    material: str
    origin: tuple[float, float, float]   # centre of the start face
    axis: str                            # direction the part extends, e.g. "+x"
    length: float
    wall: float
    # round_tube: diameters at start and end (equal = cylinder, different = cone)
    od: float | None = None
    od_end: float | None = None
    # rect_tube: (u, v) outer size at start and end (equal = prism, different = frustum)
    size: tuple[float, float] | None = None
    size_end: tuple[float, float] | None = None
    note: str = ""
    # arch_tube: a closed end is a solid cap, one wall thick, across the tunnel (the tunnel is open at both ends otherwise)
    closed_start: bool = False
    closed_end: bool = False

    # Inside sizes: what the owner measures and cares about. Equal to the outside size for a solid part.
    @property
    def inside_od(self) -> float | None:
        return None if self.od is None else self.od - 2 * self.wall

    @property
    def inside_od_end(self) -> float | None:
        return None if self.od_end is None else self.od_end - 2 * self.wall

    @property
    def inside_size(self) -> tuple[float, float] | None:
        return None if self.size is None else (self.size[0] - 2 * self.wall, self.size[1] - 2 * self.wall)

    @property
    def inside_size_end(self) -> tuple[float, float] | None:
        return None if self.size_end is None else (self.size_end[0] - 2 * self.wall, self.size_end[1] - 2 * self.wall)


WALL_DIRECTIONS = ("+x", "-x", "+y", "-y")


@dataclass(frozen=True)
class Opening:
    """A rectangular hole through one vertical wall of a rect_tube, with an optional sloping top (draft),
    or through one side of an arch_tube (straight through; `center` is then measured from the start face).

    Heights are measured up from the floor (`Spec.floor_z`), in mm. `center` is the position of the hole
    along the wall, measured from the part's centre line toward +x (walls +y/-y) or +y (walls +x/-x)."""
    id: str
    part: str
    wall: str                # direction the wall faces: "+x", "-x", "+y" or "-y"
    width: float
    center: float = 0.0
    bottom: float = 0.0      # height of the hole's lower edge above the floor (0 = on the floor)
    height_inner: float = 0.0   # height of the top edge above the floor on the inside face
    height_outer: float = 0.0   # ... and on the outside face (equal = straight hole)
    note: str = ""


IMPORT_SOURCES = ("scan_tunnel",)       # models built outside Duct Studio: the metal tunnel from Scan Studio's model/tunnel.yaml
HORIZONTAL_AXES = ("+x", "-x", "+y", "-y")


@dataclass(frozen=True)
class Import:
    """A ready-made model placed on the end face of a part: its start face sits on that face, and it runs away from the part.
    Only horizontal parts can be attached to. `offset` shifts it afterwards (x, y, z in the model frame)."""
    id: str
    label: str
    source: str
    part: str
    end: str                          # "end" (the face the part's axis points at) or "start"
    offset: tuple[float, float, float] = (0.0, 0.0, 0.0)
    material: str = "metal"           # one of the spec's materials: the metal tunnel taken from the scan is steel
    note: str = ""


@dataclass(frozen=True)
class Spec:
    name: str
    units: str
    materials: dict
    parts: tuple[Part, ...]
    centerline: tuple[tuple[float, float, float], ...] = ()
    floor_z: float = 0.0     # Z of the floor, mm: heights "above the floor" are measured from here
    openings: tuple[Opening, ...] = ()
    imports: tuple[Import, ...] = ()
    raw: dict = field(default_factory=dict, compare=False)

    def part(self, part_id: str) -> Part:
        for p in self.parts:
            if p.id == part_id:
                return p
        raise KeyError(part_id)


def _num(value, where: str, positive: bool = True) -> float:
    """A finite number, positive unless `positive` is False (then zero or more)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise SpecError(f"{where}: expected a number, got {value!r}")
    if positive and value <= 0:
        raise SpecError(f"{where}: must be greater than 0, got {value}")
    if not positive and value < 0:
        raise SpecError(f"{where}: must not be negative, got {value}")
    return float(value)


def _vec(value, n: int, where: str, positive: bool = False) -> tuple[float, ...]:
    if not isinstance(value, (list, tuple)) or len(value) != n:
        raise SpecError(f"{where}: expected a list of {n} numbers, got {value!r}")
    out = []
    for i, v in enumerate(value):
        if positive:
            out.append(_num(v, f"{where}[{i}]"))
        elif isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise SpecError(f"{where}[{i}]: expected a number, got {v!r}")
        else:
            out.append(float(v))
    return tuple(out)


def _parse_arch(raw: dict, where: str, common: dict) -> Part:
    """A tunnel: straight sides and floor, with a semicircular arch on top. Given by its INSIDE width and
    total inside height (arch included) and the wall; the floor has the same thickness as the walls.
    The origin is the centre of the start face at the inside floor level; the part runs horizontally."""
    if common["axis"] not in ("+x", "-x", "+y", "-y"):
        raise SpecError(f"{where}.axis: an arch_tube runs horizontally (+x, -x, +y or -y), got {common['axis']!r}")
    for key in ("size", "size_end", "inside_end", "od", "bore"):
        if key in raw:
            raise SpecError(f"{where}.{key}: not used by an arch_tube (give 'inside: [width, height]' and 'wall')")
    wall = common["wall"]
    if wall <= 0:
        raise SpecError(f"{where}.wall: needed (greater than 0) for an arch_tube")
    width, height = _vec(raw.get("inside"), 2, f"{where}.inside", positive=True)
    if height < width / 2:
        raise SpecError(f"{where}.inside: the height {height} must be at least half the width ({width / 2}): the arch is a half circle")
    size = (width + 2 * wall, height + 2 * wall)
    caps = {}
    for key in ("closed_start", "closed_end"):
        caps[key] = raw.get(key, False)
        if not isinstance(caps[key], bool):
            raise SpecError(f"{where}.{key}: expected true or false, got {caps[key]!r}")
    if (caps["closed_start"] + caps["closed_end"]) * wall >= common["length"]:
        raise SpecError(f"{where}: the closed ends leave no tunnel in a {common['length']} mm length")
    return Part(**common, size=size, size_end=size, **caps)


def _parse_part(raw: dict, index: int, materials: dict) -> Part:
    if not isinstance(raw, dict):
        raise SpecError(f"parts[{index}]: expected a mapping")
    pid = raw.get("id")
    if not isinstance(pid, str) or not pid or "/" in pid or " " in pid:
        raise SpecError(f"parts[{index}].id: needs a non-empty text without spaces or '/', got {pid!r}")
    where = f"part '{pid}'"
    kind = raw.get("kind")
    if kind not in KINDS:
        raise SpecError(f"{where}.kind: must be one of {KINDS}, got {kind!r}")
    material = raw.get("material")
    if material not in materials:
        raise SpecError(f"{where}.material: must be one of {sorted(materials)}, got {material!r}")
    axis = raw.get("axis")
    if axis not in AXES:
        raise SpecError(f"{where}.axis: must be one of {sorted(AXES)}, got {axis!r}")
    origin = _vec(raw.get("origin"), 3, f"{where}.origin")
    length = _num(raw.get("length"), f"{where}.length")
    wall = _num(raw.get("wall", 0), f"{where}.wall", positive=False)
    common = dict(id=pid, label=str(raw.get("label", pid)), kind=kind, material=material,
                  origin=origin, axis=axis, length=length, wall=wall, note=str(raw.get("note", "")))

    if kind != "arch_tube":
        for key in ("closed_start", "closed_end"):
            if key in raw:
                raise SpecError(f"{where}.{key}: only an arch_tube has closed ends")

    if kind == "round_tube":
        if "od" not in raw and "bore" in raw:   # the owner gave the inside diameter and the wall: outside follows
            wall = _num(raw.get("wall"), f"{where}.wall")
            common["wall"] = wall
            bore = _num(raw["bore"], f"{where}.bore")
            bore_end = _num(raw.get("bore_end", bore), f"{where}.bore_end")
            return Part(**common, od=bore + 2 * wall, od_end=bore_end + 2 * wall)
        od = _num(raw.get("od"), f"{where}.od")
        od_end = _num(raw.get("od_end", od), f"{where}.od_end")
        if "bore" in raw:  # inner diameter given instead of a wall thickness
            inner = _num(raw["bore"], f"{where}.bore")
            wall = (od - inner) / 2
            if wall <= 0:
                raise SpecError(f"{where}.bore: inner diameter {inner} must be smaller than od {od}")
            common["wall"] = wall
        if wall and wall * 2 >= min(od, od_end):
            raise SpecError(f"{where}.wall: {wall} leaves no opening in a {min(od, od_end)} mm diameter")
        return Part(**common, od=od, od_end=od_end)

    if kind == "arch_tube":
        return _parse_arch(raw, where, common)

    if "inside" in raw:                         # inside size given: outside = inside + 2 x wall
        if "size" in raw or "size_end" in raw:
            raise SpecError(f"{where}: give either 'inside' or 'size' (outside), not both")
        if wall <= 0:
            raise SpecError(f"{where}.wall: needed (greater than 0) when the size is given as 'inside'")
        inside = _vec(raw["inside"], 2, f"{where}.inside", positive=True)
        inside_end = _vec(raw.get("inside_end", list(inside)), 2, f"{where}.inside_end", positive=True)
        size = tuple(v + 2 * wall for v in inside)
        size_end = tuple(v + 2 * wall for v in inside_end)
    else:
        size = _vec(raw.get("size"), 2, f"{where}.size", positive=True)
        size_end = _vec(raw.get("size_end", list(size)), 2, f"{where}.size_end", positive=True)
    if wall and wall * 2 >= min(size + size_end):
        raise SpecError(f"{where}.wall: {wall} leaves no opening in a {min(size + size_end)} mm section")
    return Part(**common, size=size, size_end=size_end)


def _parse_opening(raw: dict, index: int, parts: dict[str, Part]) -> Opening:
    if not isinstance(raw, dict):
        raise SpecError(f"openings[{index}]: expected a mapping")
    oid = raw.get("id")
    if not isinstance(oid, str) or not oid or "/" in oid or " " in oid:
        raise SpecError(f"openings[{index}].id: needs a non-empty text without spaces or '/', got {oid!r}")
    where = f"opening '{oid}'"
    part = parts.get(raw.get("part"))
    if part is None:
        raise SpecError(f"{where}.part: must be one of {sorted(parts)}, got {raw.get('part')!r}")
    arch = part.kind == "arch_tube"
    if not arch and (part.kind != "rect_tube" or part.wall <= 0 or part.axis not in ("+z", "-z") or part.size != part.size_end):
        raise SpecError(f"{where}: openings need a hollow, vertical, untapered rect_tube or an arch_tube; '{part.id}' is not")
    wall = raw.get("wall")
    if wall not in WALL_DIRECTIONS:
        raise SpecError(f"{where}.wall: must be one of {WALL_DIRECTIONS}, got {wall!r}")
    if arch and wall[1] == part.axis[1]:
        raise SpecError(f"{where}.wall: '{part.id}' runs along {part.axis[1]}, so its sides face the other horizontal direction, not {wall}")
    width = _num(raw.get("width"), f"{where}.width")
    center = _vec([raw.get("center", 0)], 1, f"{where}.center")[0]
    bottom = _num(raw.get("bottom", 0), f"{where}.bottom", positive=False)
    height_inner = _num(raw.get("height_inner"), f"{where}.height_inner")
    height_outer = _num(raw.get("height_outer", height_inner), f"{where}.height_outer")
    if min(height_inner, height_outer) <= bottom:
        raise SpecError(f"{where}: the heights ({height_inner}, {height_outer}) must be above the bottom ({bottom})")
    if arch:
        if height_inner != height_outer:
            raise SpecError(f"{where}: a hole in an arch_tube is cut straight through; give one height (height_inner) or equal heights")
        if center - width / 2 <= 0 or center + width / 2 >= part.length:
            raise SpecError(f"{where}: the hole ({width} wide at {center}) must lie inside the {part.length} mm length; "
                            f"'center' is measured from the start face")
    else:
        along_inside = part.inside_size[0] if wall in ("+y", "-y") else part.inside_size[1]
        if abs(center) + width / 2 >= along_inside / 2:
            raise SpecError(f"{where}: the hole ({width} wide at {center}) must lie inside the {along_inside} mm wall face")
    return Opening(id=oid, part=part.id, wall=wall, width=width, center=center, bottom=bottom,
                   height_inner=height_inner, height_outer=height_outer, note=str(raw.get("note", "")))


def _parse_import(raw: dict, index: int, parts: dict[str, Part], materials: dict) -> Import:
    if not isinstance(raw, dict):
        raise SpecError(f"imports[{index}]: expected a mapping")
    iid = raw.get("id")
    if not isinstance(iid, str) or not iid or "/" in iid or " " in iid:
        raise SpecError(f"imports[{index}].id: needs a non-empty text without spaces or '/', got {iid!r}")
    where = f"import '{iid}'"
    if raw.get("source") not in IMPORT_SOURCES:
        raise SpecError(f"{where}.source: must be one of {IMPORT_SOURCES}, got {raw.get('source')!r}")
    attach = raw.get("attach")
    if not isinstance(attach, dict):
        raise SpecError(f"{where}.attach: needs part and end, for example {{part: tunnel, end: end}}")
    part = parts.get(attach.get("part"))
    if part is None:
        raise SpecError(f"{where}.attach.part: must be one of {sorted(parts)}, got {attach.get('part')!r}")
    if part.axis not in HORIZONTAL_AXES:
        raise SpecError(f"{where}.attach: '{part.id}' runs {part.axis}; only horizontal parts ({', '.join(HORIZONTAL_AXES)}) can be attached to")
    if attach.get("end") not in ("start", "end"):
        raise SpecError(f"{where}.attach.end: must be 'start' or 'end', got {attach.get('end')!r}")
    offset = _vec(raw.get("offset", [0, 0, 0]), 3, f"{where}.offset")
    material = raw.get("material", "metal")
    if material not in materials:
        raise SpecError(f"{where}.material: must be one of {sorted(materials)}, got {material!r}")
    return Import(id=iid, label=str(raw.get("label", iid)), source=raw["source"], part=part.id, end=attach["end"],
                  offset=offset, material=material, note=str(raw.get("note", "")))


def parse_spec(raw: dict) -> Spec:
    """Validate a spec mapping (already loaded from YAML) and return a Spec."""
    if not isinstance(raw, dict):
        raise SpecError("spec: expected a mapping at the top level")
    if raw.get("units", "mm") != "mm":
        raise SpecError(f"units: only 'mm' is supported, got {raw.get('units')!r}")
    materials = {**DEFAULT_MATERIALS, **(raw.get("materials") or {})}
    parts_raw = raw.get("parts")
    if not isinstance(parts_raw, list):
        raise SpecError("parts: needs a list (an empty list is fine: the model starts empty)")
    parts = tuple(_parse_part(p, i, materials) for i, p in enumerate(parts_raw))
    ids = [p.id for p in parts]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise SpecError(f"parts: duplicate ids {duplicates}")
    centerline = tuple(_vec(p, 3, f"centerline[{i}]") for i, p in enumerate(raw.get("centerline") or []))
    floor_z = _vec([raw.get("floor_z", 0)], 1, "floor_z")[0]
    openings_raw = raw.get("openings") or []
    if not isinstance(openings_raw, list):
        raise SpecError("openings: needs a list")
    part_by_id = {p.id: p for p in parts}
    openings = tuple(_parse_opening(o, i, part_by_id) for i, o in enumerate(openings_raw))
    used_ids, used_walls = set(), set()
    for o in openings:
        if o.id in used_ids:
            raise SpecError(f"openings: duplicate id '{o.id}'")
        if (o.part, o.wall) in used_walls:
            raise SpecError(f"openings: only one opening per wall; '{o.id}' is a second one in the {o.wall} wall of '{o.part}'")
        used_ids.add(o.id)
        used_walls.add((o.part, o.wall))
        _check_opening_height(o, part_by_id[o.part], floor_z)
    imports_raw = raw.get("imports") or []
    if not isinstance(imports_raw, list):
        raise SpecError("imports: needs a list")
    imports = tuple(_parse_import(i, n, part_by_id, materials) for n, i in enumerate(imports_raw))
    import_ids = [i.id for i in imports]
    if len(set(import_ids)) != len(import_ids) or set(import_ids) & set(ids):
        raise SpecError(f"imports: ids must be unique and differ from the part ids, got {import_ids}")
    return Spec(name=str(raw.get("name", "Duct")), units="mm", materials=materials, parts=parts,
                centerline=centerline, floor_z=floor_z, openings=openings, imports=imports, raw=raw)


def _check_opening_height(opening: Opening, part: Part, floor_z: float) -> None:
    """The hole must stay below the part's top end (it may start on the bottom end: a notch)."""
    if part.kind == "arch_tube":
        return    # the geometry checks the hole against the straight side and the arch
    z_ends = sorted((part.origin[2], part.origin[2] + (part.length if part.axis == "+z" else -part.length)))
    top = floor_z + max(opening.height_inner, opening.height_outer)
    if top >= z_ends[1] - 1e-6:
        raise SpecError(f"opening '{opening.id}': its top ({top} mm) reaches the top end of '{part.id}' ({z_ends[1]} mm)")


def load_spec(path: str | Path) -> Spec:
    """Read a YAML spec file. Raises SpecError for a missing file, bad YAML or a rule violation."""
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SpecError(f"cannot read {path}: {exc}") from exc
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise SpecError(f"{path.name}: invalid YAML: {exc}") from exc
    return parse_spec(raw)
