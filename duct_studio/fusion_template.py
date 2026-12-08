"""Duct Studio export for Autodesk Fusion 360.

HOW TO RUN: in Fusion choose Utilities > Add-Ins > Scripts and Add-Ins, press the green + next to
"My Scripts", pick "Create script" (Python), and replace the generated .py file with this one.
Open or create an EMPTY design first. Set the modelling orientation to Z up
(Preferences > General > Default modeling orientation) so the model stands the right way.

What it makes
  * user parameters for every dimension (mm), named <part>_length, <part>_od, <part>_wall ...
  * one component per part, built along +Z from the origin and then moved into place
    (straight parts are extrusions, tapered parts are lofts; walls are cuts; an arch_tube is drawn from
    lines and an arc with its numbers, only its length is a linked parameter)
  * openings (holes through a wall, with the sloping top) as cuts in their part's component; their sizes
    are drawn from numbers, not linked to parameters, so change them in the Duct Studio model and export again
  * one component per saved sketch, holding the sketch geometry on the face plane
  * the imported metal duct as solid bodies: <id> shell (with the grille slot), <id> grille, <id> corner plates,
    <id> access cover, and <id> taps (a small circle at P1 and P2); drawn from numbers, not linked to parameters
The extrude lengths, tapers and circle diameters are driven by the user parameters; change a
parameter and the model follows. Rectangle sizes are linked where Fusion allows it (see warnings).
"""
import json
import traceback

import adsk.core
import adsk.fusion

DATA = json.loads(r'''@@DATA@@''')

MM_TO_CM = 0.1          # the Fusion API works in centimetres
warnings = []


def point(x, y, z=0.0):
    return adsk.core.Point3D.create(x * MM_TO_CM, y * MM_TO_CM, z * MM_TO_CM)


def expression(text):
    return adsk.core.ValueInput.createByString(text)


def add_parameters(design):
    for item in DATA["parameters"]:
        existing = design.userParameters.itemByName(item["name"])
        value = f'{item["value_mm"]} mm'
        if existing:
            existing.expression = value
        else:
            design.userParameters.add(item["name"], expression(value), "mm", item["comment"])


def placement(frame):
    """The transform that turns a component's local X, Y, Z into the given world axes at the given origin."""
    matrix = adsk.core.Matrix3D.create()
    origin = frame["origin_mm"]
    matrix.setWithCoordinateSystem(point(*origin), adsk.core.Vector3D.create(*frame["x"]),
                                   adsk.core.Vector3D.create(*frame["y"]), adsk.core.Vector3D.create(*frame["z"]))
    return matrix


def new_component(root, name, frame):
    # created already in place: moving an occurrence afterwards is lost in a parametric design unless a snapshot is taken
    occurrence = root.occurrences.addNewComponent(placement(frame))
    occurrence.component.name = name
    return occurrence.component


def link(parameter_owner, expr, what):
    """Drive a sketch dimension from a user parameter; Fusion refusing is reported, not fatal."""
    try:
        parameter_owner.parameter.expression = expr
    except Exception as error:   # noqa: BLE001 - the Fusion API raises plain RuntimeError
        warnings.append(f"{what}: could not link to {expr} ({error})")


def draw_arch(sketch, outline):
    """An arch_tube outline: lines and a three-point arc, in the component's local XY (mm)."""
    lines, arcs = sketch.sketchCurves.sketchLines, sketch.sketchCurves.sketchArcs
    for segment in outline:
        if segment["type"] == "line":
            lines.addByTwoPoints(point(*segment["p0"]), point(*segment["p1"]))
        else:
            arcs.addByThreePoints(point(*segment["p0"]), point(*segment["mid"]), point(*segment["p1"]))


def draw_section(component, plane, part, end, inner):
    """Sketch one cross-section (outer or inner outline, at the start or the end) and return its profile."""
    sketch = component.sketches.add(plane)
    sketch.name = f'{part["id"]} {"inner" if inner else "outer"} {"end" if end else "start"}'
    if part["kind"] == "arch_tube":
        draw_arch(sketch, part["arch"]["inner" if inner else "outer"])
        return sketch.profiles.item(0)
    names = part["params"]
    suffix = "_end" if end else ""
    wall = names.get("wall")
    if part["kind"] == "round_tube":
        diameter = part["od_end"] if end else part["od"]
        if inner:
            diameter -= 2 * part["wall"]
        circle = sketch.sketchCurves.sketchCircles.addByCenterRadius(point(0, 0), diameter / 2 * MM_TO_CM)
        base = names.get("od_end" if end and "od_end" in names else "od")
        expr = f"{base} - 2 * {wall}" if inner else base
        try:
            dim = sketch.sketchDimensions.addDiameterDimension(circle, point(diameter, diameter))
            link(dim, expr, f'{part["id"]} diameter')
        except Exception as error:   # noqa: BLE001
            warnings.append(f'{part["id"]}: no diameter dimension ({error})')
    else:
        width, depth = part["size_end"] if end else part["size"]
        if inner:
            width, depth = width - 2 * part["wall"], depth - 2 * part["wall"]
        lines = sketch.sketchCurves.sketchLines.addCenterPointRectangle(point(0, 0), point(width / 2, depth / 2))
        w_name = names.get("w_end" if end and "w_end" in names else "w")
        d_name = names.get("d_end" if end and "d_end" in names else "d")
        w_expr = f"{w_name} - 2 * {wall}" if inner else w_name
        d_expr = f"{d_name} - 2 * {wall}" if inner else d_name
        try:
            horizontal = sketch.sketchDimensions.addDistanceDimension(
                lines.item(0).startSketchPoint, lines.item(0).endSketchPoint,
                adsk.fusion.DimensionOrientations.HorizontalDimensionOrientation, point(0, -depth))
            link(horizontal, w_expr, f'{part["id"]} width')
            vertical = sketch.sketchDimensions.addDistanceDimension(
                lines.item(1).startSketchPoint, lines.item(1).endSketchPoint,
                adsk.fusion.DimensionOrientations.VerticalDimensionOrientation, point(width, 0))
            link(vertical, d_expr, f'{part["id"]} depth')
        except Exception as error:   # noqa: BLE001
            warnings.append(f'{part["id"]}: no rectangle dimensions ({error})')
    return sketch.profiles.item(0)


def offset_plane(component, length_param):
    plane_input = component.constructionPlanes.createInput()
    plane_input.setByOffset(component.xYConstructionPlane, expression(length_param))
    return component.constructionPlanes.add(plane_input)


def build_solid(component, part, inner):
    """The outer solid (new body) or the inner void (cut), as an extrusion or a loft."""
    operation = (adsk.fusion.FeatureOperations.CutFeatureOperation if inner
                 else adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
    length_name = part["params"]["length"]
    plane, distance = component.xYConstructionPlane, length_name
    if inner and part.get("closed_start") or inner and part.get("closed_end"):
        # the end caps are solid: the inner void starts one wall in from a closed start and stops one wall short of a closed end
        wall_name = part["params"]["wall"]
        caps = int(bool(part.get("closed_start"))) + int(bool(part.get("closed_end")))
        distance = f"{length_name} - {caps} * {wall_name}"
        if part.get("closed_start"):
            plane = offset_plane(component, wall_name)
    start = draw_section(component, plane, part, end=False, inner=inner)
    if part["tapered"]:
        end = draw_section(component, offset_plane(component, length_name), part, end=True, inner=inner)
        loft_input = component.features.loftFeatures.createInput(operation)
        loft_input.loftSections.add(start)
        loft_input.loftSections.add(end)
        loft_input.isSolid = True
        return component.features.loftFeatures.add(loft_input)
    extrude_input = component.features.extrudeFeatures.createInput(start, operation)
    extrude_input.setDistanceExtent(False, expression(distance))
    return component.features.extrudeFeatures.add(extrude_input)


def opening_plane(component, opening):
    """A construction plane parallel to YZ, XZ or XY through the hole's centre (Fusion's offset sign is checked)."""
    base = {"YZ": component.yZConstructionPlane, "XZ": component.xZConstructionPlane, "XY": component.xYConstructionPlane}[opening["plane"]]
    offset = opening["offset_mm"]
    if abs(offset) < 1e-9:
        return base
    for sign in (1, -1):
        plane_input = component.constructionPlanes.createInput()
        plane_input.setByOffset(base, expression(f"{sign * offset} mm"))
        plane = component.constructionPlanes.add(plane_input)
        origin = plane.geometry.origin
        got = {"YZ": origin.x, "XZ": origin.y, "XY": origin.z}[opening["plane"]]
        if abs(got / MM_TO_CM - offset) < 1e-3:
            return plane
        plane.deleteMe()
    raise RuntimeError(f'opening {opening["id"]}: could not place the sketch plane at {offset} mm')


def build_opening(component, part, opening):
    """Cut the hole: its side profile (the draft is the sloped top) extruded symmetrically over the width."""
    sketch = component.sketches.add(opening_plane(component, opening))
    sketch.name = f'{part["id"]} opening {opening["id"]}'
    points = [sketch.modelToSketchSpace(point(*p)) for p in opening["profile_mm"]]
    for first, second in zip(points, points[1:] + points[:1]):
        sketch.sketchCurves.sketchLines.addByTwoPoints(first, second)
    cut = component.features.extrudeFeatures.createInput(sketch.profiles.item(0), adsk.fusion.FeatureOperations.CutFeatureOperation)
    cut.setSymmetricExtent(expression(f'{opening["width_mm"]} mm'), True)
    component.features.extrudeFeatures.add(cut)


def build_part(root, part):
    component = new_component(root, part["id"], part["frame"])
    feature = build_solid(component, part, inner=False)
    if part["wall"] > 0:
        build_solid(component, part, inner=True)
    for opening in part.get("openings", []):
        try:
            build_opening(component, part, opening)
        except Exception:   # noqa: BLE001 - the part itself is still built
            warnings.append(f'{part["id"]}: opening {opening["id"]} failed\n{traceback.format_exc()}')
    try:
        body = feature.bodies.item(0)
        body.name = f'{part["id"]} [{part["material"]}]'
    except Exception as error:   # noqa: BLE001
        warnings.append(f'{part["id"]}: could not name the body ({error})')
    return component


def draw_shape(sketch, shape):
    lines, circles = sketch.sketchCurves.sketchLines, sketch.sketchCurves.sketchCircles
    kind = shape["type"]
    if kind == "line":
        lines.addByTwoPoints(point(shape["a1"], shape["b1"]), point(shape["a2"], shape["b2"]))
    elif kind == "rect":
        lines.addTwoPointRectangle(point(shape["a"], shape["b"]), point(shape["a"] + shape["w"], shape["b"] + shape["h"]))
    elif kind == "circle":
        circles.addByCenterRadius(point(shape["a"], shape["b"]), shape["r"] * MM_TO_CM)
    elif kind == "polyline":
        pts = shape["points"]
        for first, second in zip(pts, pts[1:]):
            lines.addByTwoPoints(point(*first), point(*second))


def build_sketch(root, item):
    component = new_component(root, f'sketch {item["name"]}', item["frame"])
    sketch = component.sketches.add(component.xYConstructionPlane)
    sketch.name = item["name"]
    for shape in item["shapes"]:
        draw_shape(sketch, shape)
    return component


def draw_outline(sketch, shape, to_sketch):
    """A polygon or circle; `to_sketch` turns the shape's two numbers into a sketch point."""
    if shape["type"] == "circle":
        sketch.sketchCurves.sketchCircles.addByCenterRadius(to_sketch(*shape["centre"]), shape["radius"] * MM_TO_CM)
        return
    points = [to_sketch(*p) for p in shape["points"]]
    for first, second in zip(points, points[1:] + points[:1]):
        sketch.sketchCurves.sketchLines.addByTwoPoints(first, second)


def profile_at(component, u, shape):
    """The profile of an outline sketched across the tunnel, u mm along it."""
    plane = component.xYConstructionPlane if abs(u) < 1e-9 else offset_plane(component, f"{u} mm")
    sketch = component.sketches.add(plane)
    draw_outline(sketch, shape, point)
    return sketch.profiles.item(0)


def prism(component, u0, u1, shape, operation):
    extrude_input = component.features.extrudeFeatures.createInput(profile_at(component, u0, shape), operation)
    extrude_input.setDistanceExtent(False, expression(f"{round(u1 - u0, 4)} mm"))
    return component.features.extrudeFeatures.add(extrude_input)


def segment_solid(component, segment, side, operation):
    """One length of the metal shell: its outer solid, or its inner void."""
    start, end = segment[side]
    if not segment["loft"]:
        return prism(component, segment["u0"], segment["u1"], start, operation)
    loft_input = component.features.loftFeatures.createInput(operation)
    loft_input.loftSections.add(profile_at(component, segment["u0"], start))
    loft_input.loftSections.add(profile_at(component, segment["u1"], end))
    loft_input.isSolid = True
    return component.features.loftFeatures.add(loft_input)


def lid(component, item, operation):
    """A flat shape on a horizontal (local XZ) plane, extruded both ways: the access cover or the access hole."""
    height = item["y"]
    plane = opening_plane(component, {"plane": "XZ", "offset_mm": height, "id": "access"})
    sketch = component.sketches.add(plane)
    draw_outline(sketch, item["shape"], lambda x, z: sketch.modelToSketchSpace(point(x, height, z)))
    extrude_input = component.features.extrudeFeatures.createInput(sketch.profiles.item(0), operation)
    extrude_input.setSymmetricExtent(expression(f'{item["thickness"]} mm'), True)
    return component.features.extrudeFeatures.add(extrude_input)


def attempt(what, build):
    """Run one step of the metal duct; a failure is reported and the rest is still built."""
    try:
        return build()
    except Exception:   # noqa: BLE001
        warnings.append(f"{what}: failed\n{traceback.format_exc()}")
        return None


def name_body(feature, name):
    try:
        feature.bodies.item(0).name = name
    except Exception as error:   # noqa: BLE001
        warnings.append(f"{name}: could not name the body ({error})")


def build_shell(component, metal):
    operations = adsk.fusion.FeatureOperations
    first = None
    for segment in metal["segments"]:
        operation = operations.NewBodyFeatureOperation if first is None else operations.JoinFeatureOperation
        feature = attempt(f'{metal["id"]} shell at {segment["u0"]} mm',
                          lambda: segment_solid(component, segment, "outer", operation))
        first = first or feature
    for segment in metal["segments"]:      # hollow it only once all the outside is there
        attempt(f'{metal["id"]} inside at {segment["u0"]} mm',
                lambda: segment_solid(component, segment, "inner", operations.CutFeatureOperation))
    for cut in metal["slot_cuts"]:
        attempt(f'{metal["id"]} grille slot', lambda: prism(
            component, cut["u0"], cut["u1"], {"type": "polygon", "points": cut["points"]}, operations.CutFeatureOperation))
    if metal["hole"]:
        attempt(f'{metal["id"]} access hole', lambda: lid(component, metal["hole"], operations.CutFeatureOperation))
    if first is not None:
        name_body(first, f'{metal["id"]} shell [{metal["material"]}]')


def build_prisms(component, metal, key, join):
    """The grille (joined into one body) or the corner plates (a body each)."""
    operations = adsk.fusion.FeatureOperations
    first = None
    for number, item in enumerate(metal[key], 1):
        operation = operations.JoinFeatureOperation if join and first is not None else operations.NewBodyFeatureOperation
        feature = attempt(f'{metal["id"]} {key} {number}', lambda: prism(
            component, item["u0"], item["u1"], {"type": "polygon", "points": item["points"]}, operation))
        if feature is not None and (not join or first is None):
            label = key if join else f"{key} {number}"
            name_body(feature, f'{metal["id"]} {label} [{metal["material"]}]')
        first = first or feature


def build_taps(component, metal):
    for tap in metal["taps"]:
        plane = offset_plane(component, f'{tap["u"]} mm')
        sketch = component.sketches.add(plane)
        sketch.name = f'{tap["name"]} at {tap["u"]} mm'
        sketch.sketchCurves.sketchCircles.addByCenterRadius(point(*tap["point"]), 10 * MM_TO_CM)


def build_metal(root, metal):
    def component(suffix):
        return new_component(root, f'{metal["id"]} {suffix}', metal["frame"])

    # separate components, so that a cut or a join in one cannot touch the bodies of another
    build_shell(component("shell"), metal)
    if metal["grille"]:
        build_prisms(component("grille"), metal, "grille", join=True)
    if metal["plates"]:
        build_prisms(component("corner plates"), metal, "plates", join=False)
    if metal["cover"]:
        cover = component("access cover")
        feature = attempt(f'{metal["id"]} access cover',
                          lambda: lid(cover, metal["cover"], adsk.fusion.FeatureOperations.NewBodyFeatureOperation))
        if feature is not None:
            name_body(feature, f'{metal["id"]} access cover [{metal["material"]}]')
    if metal["taps"]:
        taps = component("taps")
        attempt(f'{metal["id"]} taps', lambda: build_taps(taps, metal))


def run(context):
    app = adsk.core.Application.get()
    ui = app.userInterface
    try:
        design = adsk.fusion.Design.cast(app.activeProduct)
        if design is None:
            ui.messageBox("Open a design first.")
            return
        root = design.rootComponent
        add_parameters(design)
        for part in DATA["parts"]:
            try:
                build_part(root, part)
            except Exception:   # noqa: BLE001 - keep going so one bad part does not stop the rest
                warnings.append(f'{part["id"]}: failed\n{traceback.format_exc()}')
        for metal in DATA["metal"]:
            attempt(metal["id"], lambda: build_metal(root, metal))
        for item in DATA["sketches"]:
            try:
                build_sketch(root, item)
            except Exception:   # noqa: BLE001
                warnings.append(f'sketch {item["name"]}: failed\n{traceback.format_exc()}')
        summary = f'Duct Studio: {len(DATA["parts"])} parts, {len(DATA["sketches"])} sketches, {len(DATA["parameters"])} parameters.'
        if DATA["metal"]:
            summary += f' Metal ducts: {len(DATA["metal"])}.'
        if warnings:
            summary += "\n\nWarnings:\n" + "\n".join(warnings[:15])
        ui.messageBox(summary)
    except Exception:   # noqa: BLE001
        ui.messageBox("Duct Studio export failed:\n" + traceback.format_exc())
