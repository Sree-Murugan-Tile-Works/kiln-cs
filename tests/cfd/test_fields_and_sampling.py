"""Tests for the plane reader (`cfd/fields.py`), the sampling script (`cfd/wsl.py`) and the residual parser (`cfd/figures.py`).

None of them needs WSL or OpenFOAM: the VTK text is the legacy ASCII form `foamPostProcess cutPlaneSurface` writes (checked on a real
file on 2026-12-12), cut down to two triangles.
"""

from pathlib import Path

import numpy as np
import pytest

from cfd import fields, figures, wsl

VTK = """# vtk DataFile Version 2.0
sampleSurface
ASCII
DATASET POLYDATA
POINTS 4 float
0 0 0 1 0 0
1 1 0 0 1 0
POLYGONS 2 8
3 0 1 2
3 0 2 3
POINT_DATA 4
FIELD attributes 2
p 1 4 float
1 2 3 4
U 3 4 float
3 4 0 0 0 0
0 0 2 1 2 2
"""


def write_vtk(tmp_path: Path, text: str = VTK) -> Path:
    path = tmp_path / "plane.vtk"
    path.write_text(text, encoding="ascii")
    return path


def test_read_vtk_points_polygons_and_fields(tmp_path):
    plane = fields.read_vtk(write_vtk(tmp_path))
    assert plane.points.shape == (4, 3)
    assert plane.polygons == [[0, 1, 2], [0, 2, 3]]
    assert plane.data["p"].tolist() == [1, 2, 3, 4]
    assert plane.data["U"].shape == (4, 3)
    assert plane.data["U"][0].tolist() == [3, 4, 0]


def test_speed_is_the_vector_length(tmp_path):
    plane = fields.read_vtk(write_vtk(tmp_path))
    assert fields.speed(plane)[0] == pytest.approx(5.0)
    assert fields.speed(plane)[1] == pytest.approx(0.0)


def test_triangles_split_quads_and_coords_pick_axes(tmp_path):
    plane = fields.Plane(np.arange(12, dtype=float).reshape(4, 3), [[0, 1, 2, 3]])
    assert plane.triangles().tolist() == [[0, 1, 2], [0, 2, 3]]
    assert plane.coords((1, 2)).tolist() == [[1, 2], [4, 5], [7, 8], [10, 11]]


def test_read_vtk_without_a_surface_is_an_error(tmp_path):
    with pytest.raises(ValueError, match="no surface"):
        fields.read_vtk(write_vtk(tmp_path, "# vtk DataFile Version 2.0\nempty\nASCII\n"))


def test_sample_script_cuts_each_plane_and_copies_the_files_back():
    planes = {"mid": ((0.0, 0.0, -0.014), (0, 0, 1)), "sec": ((0.0, 3.1771, 0.0), (0, 1, 0))}
    script = wsl.sample_script_text("/root/kiln-cfd/case", "/mnt/c/x/case", planes, ("p", "U"), 12)
    assert script.startswith("#!/bin/bash\nsource /opt/openfoam12/etc/bashrc\n")
    assert "mpirun --allow-run-as-root --oversubscribe -np 12 foamPostProcess -parallel -latestTime" in script
    assert "cutPlaneSurface(point=(0 0 -0.014),normal=(0 0 1),fields=(p U))" in script
    assert "cutPlaneSurface(point=(0 3.1771 0),normal=(0 1 0),fields=(p U))" in script
    assert 'fields/mid.vtk' in script and 'fields/sec.vtk' in script
    assert 'cp fields/*.vtk "/mnt/c/x/case/fields/"' in script
    assert script.rstrip().endswith("exit 0")


def test_sample_script_runs_serially_for_one_processor():
    script = wsl.sample_script_text("/d", "/s", {"a": ((0, 0, 0), (1, 0, 0))}, ("p",), 1)
    assert "mpirun" not in script and "foamPostProcess -latestTime" in script


LOG = """Time = 1s

smoothSolver:  Solving for Ux, Initial residual = 1, Final residual = 0.08, No Iterations 17
GAMG:  Solving for p, Initial residual = 1, Final residual = 0.006, No Iterations 9
GAMG:  Solving for p, Initial residual = 0.03, Final residual = 0.0002, No Iterations 3
Time = 2s

smoothSolver:  Solving for Ux, Initial residual = 0.5, Final residual = 0.04, No Iterations 10
GAMG:  Solving for p, Initial residual = 0.2, Final residual = 0.002, No Iterations 8
"""


def test_residual_history_keeps_the_first_pressure_solve_of_each_iteration(tmp_path):
    log = tmp_path / "log.foamRun"
    log.write_text(LOG)
    history = figures.residual_history(log)
    assert history["Ux"][0].tolist() == [1.0, 2.0]
    assert history["Ux"][1].tolist() == [1.0, 0.5]
    assert history["p"][1].tolist() == [1.0, 0.2]       # not 0.03, the second (consistent) solve of iteration 1
