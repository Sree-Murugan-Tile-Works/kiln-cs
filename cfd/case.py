"""Write OpenFOAM 12 cases (steady incompressible RANS, k-omega SST) for the nozzle: an axisymmetric wedge and the 3D tunnel.

Plan: `project/nozzle-cfd-plan.md`. Dev-machine only: this module only writes text files; `cfd/run_case.py` runs them in WSL.

Both kinds share the same physics settings (`FlowSetup`) so the validation run and the tunnel run are treated alike:
incompressible steady SIMPLEC, `foamRun -solver incompressibleFluid`, wall functions, a uniform velocity inlet, a fixed
pressure outlet. The solver works with kinematic pressure p/rho (m2/s2), so the pressure drop between the taps is already
dP/rho and the discharge coefficient needs no density. The wall pressure at the taps is sampled with a `sets` function object
(`boundaryPoints`) every few iterations; the post-processing averages the last ones.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path

FOAM_VERSION = "12"
INLET_PATCH, OUTLET_PATCH, WALL_PATCH = "inlet", "outlet", "walls"
WEDGE_PATCHES = ("front", "back")
WEDGE_HALF_ANGLE_DEG = 2.5          # a 5 degree wedge
CMU = 0.09                          # k-omega turbulence constant used for the inlet omega
SAMPLE_EVERY = 10                   # iterations between pressure samples
PROBE_MAX_DISTANCE_M = 0.05         # how far a tap point may be from the wall and still be snapped to it


@dataclass
class FlowSetup:
    """What a case needs to know about the flow."""
    q_m3s: float                    # total volumetric flow through the inlet
    nu: float                       # kinematic viscosity, m2/s
    inlet_area_m2: float            # full (not wedge) inlet area
    hydraulic_diameter_m: float
    axis: str = "y"                 # flow direction: 'x' (wedge cases) or 'y' (tunnel)
    turbulence_intensity: float = 0.05
    iterations: int = 1500
    processors: int = 1
    probe_points_m: list = field(default_factory=list)
    average_last: int = 200         # iterations averaged in the post-processing

    @property
    def inlet_velocity(self) -> float:
        return self.q_m3s / self.inlet_area_m2

    @property
    def turbulent_ke(self) -> float:
        return 1.5 * (self.turbulence_intensity * self.inlet_velocity) ** 2

    @property
    def turbulent_omega(self) -> float:
        length_scale = 0.07 * self.hydraulic_diameter_m
        return math.sqrt(self.turbulent_ke) / (CMU ** 0.25 * length_scale)


# ---- file helpers -------------------------------------------------------------------------------------------

def foam_file(location: str, name: str, body: str, cls: str = "dictionary") -> str:
    return (f"FoamFile\n{{\n    version     2.0;\n    format      ascii;\n    class       {cls};\n"
            f"    location    \"{location}\";\n    object      {name};\n}}\n\n{body.strip()}\n")


def _write(case: Path, relative: str, text: str) -> None:
    path = case / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _vector(setup: FlowSetup, value: float) -> str:
    components = {"x": (value, 0, 0), "y": (0, value, 0), "z": (0, 0, value)}[setup.axis]
    return "({:.10g} {:.10g} {:.10g})".format(*components)


# ---- shared dictionaries --------------------------------------------------------------------------------------

def _boundary_field(setup: FlowSetup, field_name: str, wedge: bool) -> str:
    """The boundaryField body for one field. `background` is the (empty after meshing) outer patch of the snappyHexMesh box."""
    wall = {"U": "type noSlip;", "p": "type zeroGradient;", "k": "type kqRWallFunction;\n        value $internalField;",
            "omega": "type omegaWallFunction;\n        value $internalField;",
            "nut": "type nutkWallFunction;\n        value uniform 0;"}[field_name]
    inlet = {"U": f"type fixedValue;\n        value uniform {_vector(setup, setup.inlet_velocity)};", "p": "type zeroGradient;",
             "k": "type fixedValue;\n        value $internalField;", "omega": "type fixedValue;\n        value $internalField;",
             "nut": "type calculated;\n        value uniform 0;"}[field_name]
    outlet = {"U": "type zeroGradient;", "p": "type fixedValue;\n        value uniform 0;",
              "k": "type inletOutlet;\n        inletValue $internalField;\n        value $internalField;",
              "omega": "type inletOutlet;\n        inletValue $internalField;\n        value $internalField;",
              "nut": "type calculated;\n        value uniform 0;"}[field_name]
    entries = {INLET_PATCH: inlet, OUTLET_PATCH: outlet, WALL_PATCH: wall}
    if wedge:
        entries.update({name: "type wedge;" for name in WEDGE_PATCHES})
    else:
        entries["background"] = "type zeroGradient;" if field_name != "nut" else "type calculated;\n        value uniform 0;"
    body = "\n".join(f"    {patch}\n    {{\n        {text}\n    }}" for patch, text in entries.items())
    return f'    #includeEtc "caseDicts/setConstraintTypes"\n\n{body}'


def write_fields(case: Path, setup: FlowSetup, wedge: bool) -> None:
    dims = {"U": "[0 1 -1 0 0 0 0]", "p": "[0 2 -2 0 0 0 0]", "k": "[0 2 -2 0 0 0 0]", "omega": "[0 0 -1 0 0 0 0]",
            "nut": "[0 2 -1 0 0 0 0]"}
    internal = {"U": f"uniform {_vector(setup, setup.inlet_velocity)}", "p": "uniform 0", "k": f"uniform {setup.turbulent_ke:.10g}",
                "omega": f"uniform {setup.turbulent_omega:.10g}", "nut": "uniform 0"}
    for name in dims:
        cls = "volVectorField" if name == "U" else "volScalarField"
        body = (f"dimensions      {dims[name]};\n\ninternalField   {internal[name]};\n\n"
                f"boundaryField\n{{\n{_boundary_field(setup, name, wedge)}\n}}")
        _write(case, f"0/{name}", foam_file("0", name, body, cls))


def write_constant(case: Path, setup: FlowSetup) -> None:
    _write(case, "constant/physicalProperties",
           foam_file("constant", "physicalProperties", f"viscosityModel  constant;\n\nnu              [0 2 -1 0 0 0 0] {setup.nu:.10g};"))
    _write(case, "constant/momentumTransport",
           foam_file("constant", "momentumTransport", "simulationType RAS;\n\nRAS\n{\n    model           kOmegaSST;\n    turbulence      on;\n    printCoeffs     on;\n}"))


def _probe_functions(setup: FlowSetup) -> str:
    if not setup.probe_points_m:
        return ""
    points = " ".join("({:.8g} {:.8g} {:.8g})".format(*p) for p in setup.probe_points_m)
    return f"""
functions
{{
    taps
    {{
        type            sets;
        libs            ("libsampling.so");
        executeControl  timeStep;
        executeInterval {SAMPLE_EVERY};
        writeControl    timeStep;
        writeInterval   {SAMPLE_EVERY};
        interpolationScheme cellPoint;
        setFormat       raw;
        fields          (p);
        sets
        (
            points
            {{
                type        boundaryPoints;
                points      ({points});
                maxDistance {PROBE_MAX_DISTANCE_M};
                patches     ({WALL_PATCH});
            }}
        );
    }}
}}"""


def write_system(case: Path, setup: FlowSetup, wedge: bool) -> None:
    control = f"""application     foamRun;
solver          incompressibleFluid;
startFrom       startTime;
startTime       0;
stopAt          endTime;
endTime         {setup.iterations};
deltaT          1;
writeControl    timeStep;
writeInterval   {setup.iterations};
purgeWrite      1;
writeFormat     binary;
writePrecision  8;
timeFormat      general;
timePrecision   6;
runTimeModifiable false;
{_probe_functions(setup)}"""
    _write(case, "system/controlDict", foam_file("system", "controlDict", control))
    schemes = """ddtSchemes
{
    default         steadyState;
}
gradSchemes
{
    default         Gauss linear;
    grad(U)         cellLimited Gauss linear 1;
}
divSchemes
{
    default         none;
    div(phi,U)      bounded Gauss linearUpwindV grad(U);
    div(phi,k)      bounded Gauss upwind;
    div(phi,omega)  bounded Gauss upwind;
    div((nuEff*dev2(T(grad(U))))) Gauss linear;
}
laplacianSchemes
{
    default         Gauss linear corrected;
}
interpolationSchemes
{
    default         linear;
}
snGradSchemes
{
    default         corrected;
}
wallDist
{
    method          meshWave;
}"""
    _write(case, "system/fvSchemes", foam_file("system", "fvSchemes", schemes))
    solution = """solvers
{
    p
    {
        solver          GAMG;
        smoother        GaussSeidel;
        tolerance       1e-8;
        relTol          0.01;
    }
    "(U|k|omega)"
    {
        solver          smoothSolver;
        smoother        GaussSeidel;
        tolerance       1e-9;
        relTol          0.1;
        nSweeps         1;
    }
}
SIMPLE
{
    nNonOrthogonalCorrectors 1;
    consistent      yes;
}
relaxationFactors
{
    equations
    {
        U               0.9;
        k               0.7;
        omega           0.7;
    }
}"""
    _write(case, "system/fvSolution", foam_file("system", "fvSolution", solution))


def write_meta(case: Path, kind: str, setup: FlowSetup, extra: dict) -> None:
    """case.json: everything the post-processing needs, so it does not depend on the case files."""
    _write(case, "case.json", json.dumps({"kind": kind, "setup": asdict(setup), **extra}, indent=2))


# ---- axisymmetric wedge ---------------------------------------------------------------------------------------

def wedge_block_mesh_dict(profile: list, dx_m: float, radial_cells: int, wall_ratio: float) -> str:
    """blockMeshDict for a 5 degree wedge of a body of revolution about the x axis.

    `profile` is [(x_m, radius_m), ...] breakpoints joined by straight lines, one block per interval. The radial cell count is
    the same in every block (so neighbouring faces match) and graded towards the wall: `wall_ratio` is the wall cell size over
    the axis cell size. The two axis vertices of a block coincide (a collapsed hex), which blockMesh turns into a wedge mesh.
    """
    sin, cos = math.sin(math.radians(WEDGE_HALF_ANGLE_DEG)), math.cos(math.radians(WEDGE_HALF_ANGLE_DEG))
    vertices, blocks = [], []
    for x, radius in profile:
        vertices += [(x, 0.0, 0.0), (x, radius * cos, -radius * sin), (x, radius * cos, radius * sin)]
    for i in range(len(profile) - 1):
        ax0, back0, front0 = 3 * i, 3 * i + 1, 3 * i + 2
        ax1, back1, front1 = 3 * (i + 1), 3 * (i + 1) + 1, 3 * (i + 1) + 2
        cells = max(2, math.ceil((profile[i + 1][0] - profile[i][0]) / dx_m))
        blocks.append(f"    hex ({ax0} {ax1} {back1} {back0} {ax0} {ax1} {front1} {front0}) ({cells} {radial_cells} 1) "
                      f"simpleGrading (1 {wall_ratio:.6g} 1)")
    last = len(profile) - 1
    # Faces use blockMesh's standard outward hex-face orderings; the end faces collapse to triangles on the axis.
    inlet = "        (0 0 2 1)"
    outlet = f"        ({3 * last} {3 * last + 1} {3 * last + 2} {3 * last})"
    walls = "\n".join(f"        ({3 * i + 1} {3 * i + 2} {3 * (i + 1) + 2} {3 * (i + 1) + 1})" for i in range(last))
    backs = "\n".join(f"        ({3 * i} {3 * i + 1} {3 * (i + 1) + 1} {3 * (i + 1)})" for i in range(last))
    fronts = "\n".join(f"        ({3 * i} {3 * (i + 1)} {3 * (i + 1) + 2} {3 * i + 2})" for i in range(last))
    verts = "\n".join("    ({:.8g} {:.8g} {:.8g})".format(*v) for v in vertices)
    return f"""scale 1;

vertices
(
{verts}
);

blocks
(
{chr(10).join(blocks)}
);

edges ();

boundary
(
    {INLET_PATCH}
    {{
        type patch;
        faces
        (
{inlet}
        );
    }}
    {OUTLET_PATCH}
    {{
        type patch;
        faces
        (
{outlet}
        );
    }}
    {WALL_PATCH}
    {{
        type wall;
        faces
        (
{walls}
        );
    }}
    {WEDGE_PATCHES[1]}
    {{
        type wedge;
        faces
        (
{backs}
        );
    }}
    {WEDGE_PATCHES[0]}
    {{
        type wedge;
        faces
        (
{fronts}
        );
    }}
);

mergePatchPairs ();
"""


def write_axisym_case(case: Path, profile: list, setup: FlowSetup, *, dx_m: float = 0.01, radial_cells: int = 30,
                      wall_ratio: float = 0.3, kind: str = "axisym", extra: dict | None = None) -> None:
    """A complete wedge case along +x for the radius profile. `setup.axis` must be 'x'."""
    if setup.axis != "x":
        raise ValueError("wedge cases run along x")
    case.mkdir(parents=True, exist_ok=True)
    write_fields(case, setup, wedge=True)
    write_constant(case, setup)
    write_system(case, setup, wedge=True)
    _write(case, "system/blockMeshDict", foam_file("system", "blockMeshDict", wedge_block_mesh_dict(profile, dx_m, radial_cells, wall_ratio)))
    _write(case, "Allrun", "#!/bin/bash\ncd \"${0%/*}\" || exit 1\nsource /opt/openfoam12/etc/bashrc\nset -e\n"
                           "blockMesh > log.blockMesh 2>&1\ncheckMesh > log.checkMesh 2>&1\nfoamRun > log.foamRun 2>&1\n")
    write_meta(case, kind, setup, extra or {})


# ---- 3D tunnel -----------------------------------------------------------------------------------------------

def tunnel_snappy_dict(inside_point_m: tuple, refinement_level: int, features: bool) -> str:
    return f"""castellatedMesh true;
snap            true;
addLayers       false;

geometry
{{
    tunnel
    {{
        type triSurfaceMesh;
        file "tunnel.stl";
        regions
        {{
            {INLET_PATCH}  {{ name {INLET_PATCH}; }}
            {OUTLET_PATCH} {{ name {OUTLET_PATCH}; }}
            {WALL_PATCH}   {{ name {WALL_PATCH}; }}
        }}
    }}
}}

castellatedMeshControls
{{
    maxLocalCells       2000000;
    maxGlobalCells      8000000;
    minRefinementCells  10;
    maxLoadUnbalance    0.10;
    nCellsBetweenLevels 3;
    features ();
    refinementSurfaces
    {{
        tunnel
        {{
            level ({refinement_level} {refinement_level});
            regions
            {{
                {INLET_PATCH}  {{ level ({refinement_level} {refinement_level}); patchInfo {{ type patch; }} }}
                {OUTLET_PATCH} {{ level ({refinement_level} {refinement_level}); patchInfo {{ type patch; }} }}
                {WALL_PATCH}   {{ level ({refinement_level} {refinement_level}); patchInfo {{ type wall; }} }}
            }}
        }}
    }}
    resolveFeatureAngle 30;
    refinementRegions {{}}
    insidePoint ({inside_point_m[0]:.5f} {inside_point_m[1]:.5f} {inside_point_m[2]:.5f});
    allowFreeStandingZoneFaces true;
}}

snapControls
{{
    nSmoothPatch    3;
    tolerance       2.0;
    nSolveIter      50;
    nRelaxIter      5;
    nFeatureSnapIter 10;
    implicitFeatureSnap false;
    explicitFeatureSnap false;
    multiRegionFeatureSnap false;
}}

addLayersControls
{{
    relativeSizes true;
    layers {{}}
    expansionRatio 1.0;
    finalLayerThickness 0.3;
    minThickness 0.1;
}}

meshQualityControls
{{
    #include "meshQualityDict"
}}

mergeTolerance 1e-6;
"""


def tunnel_block_mesh_dict(bounds_m: tuple, cell_m: float) -> str:
    (x0, y0, z0), (x1, y1, z1) = bounds_m
    cells = [max(1, math.ceil((hi - lo) / cell_m)) for lo, hi in ((x0, x1), (y0, y1), (z0, z1))]
    return f"""scale 1;

vertices
(
    ({x0:.5f} {y0:.5f} {z0:.5f}) ({x1:.5f} {y0:.5f} {z0:.5f}) ({x1:.5f} {y1:.5f} {z0:.5f}) ({x0:.5f} {y1:.5f} {z0:.5f})
    ({x0:.5f} {y0:.5f} {z1:.5f}) ({x1:.5f} {y0:.5f} {z1:.5f}) ({x1:.5f} {y1:.5f} {z1:.5f}) ({x0:.5f} {y1:.5f} {z1:.5f})
);

blocks
(
    hex (0 1 2 3 4 5 6 7) ({cells[0]} {cells[1]} {cells[2]}) simpleGrading (1 1 1)
);

edges ();

boundary
(
    background
    {{
        type patch;
        faces
        (
            (0 4 7 3) (1 2 6 5) (0 1 5 4) (3 7 6 2) (0 3 2 1) (4 5 6 7)
        );
    }}
);

mergePatchPairs ();
"""


def write_tunnel_case(case: Path, domain, setup: FlowSetup, *, cell_mm: float = 40.0, refinement_level: int = 2,
                      obstacles: list | None = None, extra: dict | None = None) -> None:
    """A complete 3D case: background box, snappyHexMesh set-up, the tunnel STL, fields and a parallel Allrun."""
    from cfd import geometry          # local import: keeps this module free of the scan_studio dependency for the wedge tests

    if setup.axis != "y":
        raise ValueError("the tunnel runs along y")
    case.mkdir(parents=True, exist_ok=True)
    write_fields(case, setup, wedge=False)
    write_constant(case, setup)
    write_system(case, setup, wedge=False)
    geometry.write_stl(case / "constant" / "geometry" / "tunnel.stl", domain, obstacles)
    pad = 0.05
    low, high = domain.vertices.min(axis=0) - pad, domain.vertices.max(axis=0) + pad
    _write(case, "system/blockMeshDict", foam_file("system", "blockMeshDict", tunnel_block_mesh_dict((tuple(low), tuple(high)), cell_mm * 1e-3)))
    _write(case, "system/snappyHexMeshDict", foam_file("system", "snappyHexMeshDict", tunnel_snappy_dict((0.0123, 0.5031, 0.0071), refinement_level, bool(obstacles))))
    _write(case, "system/meshQualityDict", foam_file("system", "meshQualityDict", '#includeEtc "caseDicts/mesh/generation/meshQualityDict"\n\nminFaceWeight 0.02;'))
    _write(case, "system/decomposeParDict", foam_file("system", "decomposeParDict",
           f"numberOfSubdomains {setup.processors};\n\ndecomposer      scotch;\n\ndistributor     ptscotch;"))
    n = setup.processors
    _write(case, "Allrun", f"""#!/bin/bash
cd "${{0%/*}}" || exit 1
source /opt/openfoam12/etc/bashrc
set -e
MPI="mpirun --allow-run-as-root --oversubscribe -np {n}"
blockMesh > log.blockMesh 2>&1
decomposePar -copyZero > log.decomposePar 2>&1
$MPI snappyHexMesh -parallel -overwrite > log.snappyHexMesh 2>&1
$MPI checkMesh -parallel > log.checkMesh 2>&1
$MPI foamRun -parallel > log.foamRun 2>&1
""")
    write_meta(case, "tunnel", setup, extra or {})
