"""Pressure samples to discharge coefficient (synthetic data, no OpenFOAM)."""
import json
import math

import numpy as np
import pytest

from cfd import postprocess

A1, A2 = 0.9, 0.36


def ideal_q(dp):
    return A2 * postprocess.approach_factor(A1, A2) * math.sqrt(2 * dp)


def test_discharge_coefficient_is_one_for_the_ideal_flow():
    assert postprocess.discharge_coefficient(ideal_q(25.0), A1, A2, 25.0) == pytest.approx(1.0)


def test_discharge_coefficient_scales_with_flow():
    assert postprocess.discharge_coefficient(0.97 * ideal_q(25.0), A1, A2, 25.0) == pytest.approx(0.97)


def test_approach_factor_matches_its_definition():
    assert postprocess.approach_factor(A1, A2) == pytest.approx(1 / math.sqrt(1 - (A2 / A1) ** 2))


@pytest.mark.parametrize("dp", [0.0, -3.0])
def test_no_positive_pressure_drop_is_an_error(dp):
    with pytest.raises(ValueError):
        postprocess.discharge_coefficient(1.0, A1, A2, dp)


def test_throat_not_smaller_than_inlet_is_an_error():
    with pytest.raises(ValueError):
        postprocess.approach_factor(0.3, 0.3)


def write_samples(case_dir, rows):
    """rows: {iteration: [p per probe]} written like OpenFOAM's raw sets."""
    for iteration, pressures in rows.items():
        folder = case_dir / "postProcessing" / "taps" / str(iteration)
        folder.mkdir(parents=True)
        lines = [f"{i} 0 0 {p}" for i, p in enumerate(pressures)]
        (folder / "points_p.xy").write_text("\n".join(lines) + "\n")


def test_samples_are_read_in_time_order_and_averaged_over_the_last_window(tmp_path):
    write_samples(tmp_path, {100: [5.0, 1.0], 20: [99.0, 99.0], 90: [4.0, 1.0], 110: [6.0, 1.0]})
    times, pressures = postprocess.read_samples(tmp_path)
    assert list(times) == [20, 90, 100, 110]
    mean, std = postprocess.window_mean(times, pressures, last=20)
    assert mean.tolist() == [5.0, 1.0] and std[1] == 0.0


def test_missing_samples_are_reported(tmp_path):
    with pytest.raises(FileNotFoundError):
        postprocess.read_samples(tmp_path)


def test_changing_number_of_probe_points_is_an_error(tmp_path):
    write_samples(tmp_path, {10: [1.0, 2.0], 20: [1.0]})
    with pytest.raises(ValueError):
        postprocess.read_samples(tmp_path)


def test_analyse_case_recovers_the_known_coefficient(tmp_path):
    dp, c_true = 30.0, 0.96
    q = c_true * ideal_q(dp)
    meta = {"kind": "tunnel", "setup": {"q_m3s": q, "nu": 2.7e-5, "inlet_area_m2": 1.1, "average_last": 50},
            "a1_m2": A1, "a2_m2": A2, "tap_index": {"p1": 0, "p2": 1}, "ring_index": {"p1": [2, 3], "p2": [4, 5]}}
    (tmp_path / "case.json").write_text(json.dumps(meta))
    write_samples(tmp_path, {i: [dp, 0.0, dp + 1, dp - 1, 0.5, -0.5] for i in range(10, 201, 10)})
    result = postprocess.analyse_case(tmp_path)
    assert result["c_tap"] == pytest.approx(c_true)
    assert result["c_ring"] == pytest.approx(c_true)             # the ring points average to the same drop
    assert result["dp_relative_spread"] == pytest.approx(0.0)
    assert result["beta"] == pytest.approx(math.sqrt(A2 / A1))
    assert result["throat_velocity_m_s"] == pytest.approx(q / A2)
    assert "0.9600" in postprocess.format_table([result], reference=1.0)


def test_unsettled_case_shows_a_spread(tmp_path):
    meta = {"kind": "x", "setup": {"q_m3s": 1.0, "nu": 1e-5, "inlet_area_m2": 1.0, "average_last": 100},
            "a1_m2": A1, "a2_m2": A2, "tap_index": {"p1": 0, "p2": 1}}
    (tmp_path / "case.json").write_text(json.dumps(meta))
    write_samples(tmp_path, {10: [10.0, 0.0], 20: [30.0, 0.0], 30: [10.0, 0.0], 40: [30.0, 0.0]})
    assert postprocess.analyse_case(tmp_path)["dp_relative_spread"] > 0.3


def test_c_versus_tap_position_uses_local_areas_and_skips_non_positive_drops(tmp_path):
    dp, c_true = 30.0, 0.9
    q = c_true * ideal_q(dp)
    # probes: 0 = P1 tap, 1 = P2 tap, 2..4 = P1 line (areas A1, 1.2 and 0.3, the last smaller than the throat), 5..7 = P2 line
    lines = {"p1": {"u_mm": [100.0, 200.0, 300.0], "area_m2": [A1, 1.2, 0.3], "index": [2, 3, 4]},
             "p2": {"u_mm": [400.0, 500.0, 600.0], "area_m2": [A2, A2, A2], "index": [5, 6, 7]}}
    meta = {"kind": "axisym", "setup": {"q_m3s": q, "nu": 1e-5, "inlet_area_m2": 1.1, "average_last": 50},
            "a1_m2": A1, "a2_m2": A2, "tap_index": {"p1": 0, "p2": 1}, "wall_lines": lines}
    (tmp_path / "case.json").write_text(json.dumps(meta))
    pressures = [dp, 0.0, dp, dp, dp, 0.0, 10.0, 40.0]            # the last P2-line point is above P1: no drop, must be skipped
    write_samples(tmp_path, {i: pressures for i in range(10, 101, 10)})
    result = postprocess.analyse_case(tmp_path)
    p2 = result["c_vs_p2_position"]
    assert [e["u_mm"] for e in p2] == [400.0, 500.0]
    assert p2[0]["c"] == pytest.approx(c_true)                      # same drop as the tap
    assert p2[1]["c"] > p2[0]["c"]                                  # smaller drop, larger C
    p1 = result["c_vs_p1_position"]
    assert [e["u_mm"] for e in p1] == [100.0, 200.0]                # an area not larger than the throat (0.3 < 0.36) is skipped
    assert p1[0]["c"] == pytest.approx(c_true)
    assert p1[1]["c"] == pytest.approx(postprocess.discharge_coefficient(q, 1.2, A2, dp))      # the local area sets E
