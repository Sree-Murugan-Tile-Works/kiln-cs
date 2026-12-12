"""The OpenFOAM case writers and the run helpers (text only: no OpenFOAM, no WSL)."""
import json
import math
from pathlib import Path

import pytest

from cfd import case, geometry, profiles, run_case, wsl
from scan_studio.tunnel import load_spec

SPEC = load_spec()
TAPS = {"p1": [-111.4, SPEC["start_scan_y"] + 3177.1, -3.2], "p2": [101.9, SPEC["start_scan_y"] + 3676.4, -225.1]}


def wedge_setup(**changes):
    values = dict(q_m3s=0.8, nu=1.5e-5, inlet_area_m2=math.pi * 0.1 ** 2, hydraulic_diameter_m=0.2, axis="x", iterations=100,
                  probe_points_m=[(0.5, 0.1, 0.0), (1.2, 0.065, 0.0)])
    values.update(changes)
    return case.FlowSetup(**values)


def test_setup_derives_inlet_velocity_and_turbulence():
    s = wedge_setup()
    assert s.inlet_velocity == pytest.approx(0.8 / (math.pi * 0.01))
    assert s.turbulent_ke == pytest.approx(1.5 * (0.05 * s.inlet_velocity) ** 2)
    assert s.turbulent_omega == pytest.approx(math.sqrt(s.turbulent_ke) / (0.09 ** 0.25 * 0.07 * 0.2))


def test_wedge_case_files(tmp_path):
    profile = profiles.venturi_profile()
    setup = wedge_setup(inlet_area_m2=profile.inlet_area_m2)
    case.write_axisym_case(tmp_path / "c", profile.points, setup, extra={"a1_m2": 1.0, "a2_m2": 0.4, "tap_index": {"p1": 0, "p2": 1}})
    root = tmp_path / "c"
    for name in ("0/U", "0/p", "0/k", "0/omega", "0/nut", "constant/physicalProperties", "constant/momentumTransport",
                 "system/controlDict", "system/fvSchemes", "system/fvSolution", "system/blockMeshDict", "Allrun", "case.json"):
        assert (root / name).is_file(), name
    mesh = (root / "system/blockMeshDict").read_text()
    assert mesh.count("hex (") == len(profile.points) - 1
    assert "type wedge;" in mesh
    u = (root / "0/U").read_text()
    assert f"{setup.inlet_velocity:.10g} 0 0" in u.replace("(", "").replace(")", "")         # flow along +x
    assert (root / "0/p").read_text().count("wedge") == 2
    assert "kOmegaSST" in (root / "constant/momentumTransport").read_text()
    control = (root / "system/controlDict").read_text()
    assert "endTime         100;" in control and "boundaryPoints" in control and "(0.5 0.1 0)" in control
    assert json.loads((root / "case.json").read_text())["setup"]["q_m3s"] == 0.8


def test_wedge_case_rejects_the_wrong_axis(tmp_path):
    with pytest.raises(ValueError):
        case.write_axisym_case(tmp_path / "c", [(0, 0.1), (1, 0.1)], wedge_setup(axis="y"))


def test_wedge_block_mesh_uses_matching_radial_cells_in_every_block():
    text = case.wedge_block_mesh_dict([(0, 0.1), (1, 0.1), (1.5, 0.05)], dx_m=0.1, radial_cells=12, wall_ratio=0.3)
    assert text.count(" 12 1) simpleGrading (1 0.3 1)") == 2
    assert "(10 12 1)" in text and "(5 12 1)" in text


def test_tunnel_case_files(tmp_path):
    domain = geometry.build_domain(SPEC, 690.0)
    setup = case.FlowSetup(q_m3s=3.2, nu=2.7e-5, inlet_area_m2=domain.inlet_area_m2, hydraulic_diameter_m=1.05, axis="y",
                           processors=6, probe_points_m=[(0.0, 3.1, 0.5)])
    case.write_tunnel_case(tmp_path / "t", domain, setup, cell_mm=40.0)
    root = tmp_path / "t"
    assert (root / "constant/geometry/tunnel.stl").stat().st_size > 1e6
    assert "numberOfSubdomains 6;" in (root / "system/decomposeParDict").read_text()
    assert "insidePoint" in (root / "system/snappyHexMeshDict").read_text()
    assert "-np 6" in (root / "Allrun").read_text() and "snappyHexMesh -parallel -overwrite" in (root / "Allrun").read_text()
    assert f"uniform (0 {setup.inlet_velocity:.10g} 0)" in (root / "0/U").read_text()          # flow along +y
    background = (root / "system/blockMeshDict").read_text()
    assert "hex (0 1 2 3 4 5 6 7)" in background
    assert "background" in (root / "0/p").read_text()


def test_tunnel_case_rejects_the_wrong_axis(tmp_path):
    with pytest.raises(ValueError):
        case.write_tunnel_case(tmp_path / "t", geometry.build_domain(SPEC, 690.0), wedge_setup(axis="x"))


def test_kinematic_viscosity_of_hot_gas_is_about_2_7_e_minus_5():
    assert run_case.kinematic_viscosity(139.0) == pytest.approx(2.7e-5, rel=0.05)
    assert run_case.kinematic_viscosity(20.0) == pytest.approx(1.5e-5, rel=0.1)


def test_case_names_are_safe_directory_names():
    assert run_case.case_name("tunnel", 3.2, "c40") == "tunnel_q3p20_c40"


def test_windows_path_becomes_a_wsl_path():
    assert wsl.to_wsl_path(Path("C:/Users/x/a b/c")) == "/mnt/c/Users/x/a b/c"
    assert wsl.to_wsl_path(Path("D:/data")) == "/mnt/d/data"


def test_run_script_copies_in_runs_and_copies_the_samples_back():
    text = wsl.run_script_text("/mnt/c/src", "/root/kiln-cfd/x")
    assert 'cp -r "/mnt/c/src" "/root/kiln-cfd/x"' in text
    assert "bash ./Allrun" in text and 'cp -r postProcessing "/mnt/c/src/"' in text
    assert text.index("bash ./Allrun") < text.index("cp -r postProcessing")


def test_line_positions_cover_the_contraction_and_throat():
    us = run_case.line_positions_mm()
    assert us[0] == run_case.LINE_FROM_MM and us[-1] == run_case.LINE_TO_MM
    assert {round(b - a, 6) for a, b in zip(us, us[1:])} == {run_case.LINE_STEP_MM}


def test_axisym_case_carries_the_wall_line_and_the_tap_indices(tmp_path, monkeypatch):
    monkeypatch.setattr(run_case, "OUT", tmp_path)
    profile = profiles.nozzle_profile(SPEC, TAPS, 690.0)
    path = run_case.prepare_wedge("axisym", profile, 3.0, 2.7e-5, 100, "t")
    meta = json.loads((path / "case.json").read_text())
    lines = meta["wall_lines"]
    n = len(run_case.line_positions_mm())
    assert len(lines["p2"]["index"]) == n and lines["p2"]["index"][0] == 2                         # after the two taps
    assert len(meta["setup"]["probe_points_m"]) == 2 + n
    assert meta["tap_index"] == {"p1": 0, "p2": 1}


def test_tunnel_case_carries_rings_and_wall_lines(tmp_path, monkeypatch):
    monkeypatch.setattr(run_case, "OUT", tmp_path)
    path = run_case.prepare_tunnel(3.0, 2.7e-5, SPEC, TAPS, throat_inside_mm=690.0, cell_mm=80.0, iterations=50, processors=4,
                                   obstacles=False, suffix="t")
    meta = json.loads((path / "case.json").read_text())
    n_line = len(run_case.line_positions_mm())
    assert len(meta["setup"]["probe_points_m"]) == 2 + 16 + 2 * n_line
    assert meta["ring_index"]["p2"] == list(range(10, 18))
    assert meta["wall_lines"]["p1"]["index"][0] == 18 and meta["wall_lines"]["p2"]["index"][0] == 18 + n_line
    assert (path / "constant/geometry/tunnel.stl").is_file()


def test_obstacle_case_is_named_apart_and_has_more_triangles(tmp_path, monkeypatch):
    monkeypatch.setattr(run_case, "OUT", tmp_path)
    plain = run_case.prepare_tunnel(3.0, 2.7e-5, SPEC, TAPS, throat_inside_mm=690.0, cell_mm=80.0, iterations=50, processors=4, obstacles=False)
    plates = run_case.prepare_tunnel(3.0, 2.7e-5, SPEC, TAPS, throat_inside_mm=690.0, cell_mm=80.0, iterations=50, processors=4, obstacles=True)
    assert plain.name != plates.name and plates.name.startswith("tunnel_obstacles")
    count = lambda p: (p / "constant/geometry/tunnel.stl").read_text().count("facet normal")
    assert count(plates) > count(plain)
