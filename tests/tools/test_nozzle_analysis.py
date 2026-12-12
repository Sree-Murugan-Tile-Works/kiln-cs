"""Tests for tools/nozzle_analysis.py: the geometry-derived nozzle flow against the legacy formula."""

import math

import pytest

from scan_studio.tunnel import load_spec
from tools import nozzle_analysis as na
from tools.legacy_flow import legacy_flow

# Tap positions in the scan frame that land in the contraction (P1) and in the throat (P2), like the real taps.
# Only y matters here: u = y - start_scan_y.
START_SCAN_Y = load_spec()["start_scan_y"]
TAPS = {"p1": [0.0, START_SCAN_Y + 3177.0, 0.0], "p2": [0.0, START_SCAN_Y + 3676.0, 0.0]}
SCAN_OUTLINE_MM = 622.6


# ---- the equation -------------------------------------------------------------------------------------------

def test_ideal_flow_equals_the_legacy_shape_when_the_approach_factor_is_one():
    # A huge upstream area makes beta -> 0 and E -> 1; with c = 1, z = 1 and the same constants it must match legacy_flow.
    a2, molar_mass = 0.3, 0.0295
    constants = {"c": 1.0, "a2": a2, "z": 1.0, "r": na.R_UNIVERSAL, "m": molar_mass, "k": 1.4}
    legacy = legacy_flow(140.0, 130.0, 100.0, constants=constants) / 1000.0
    ideal = na.ideal_flow(130.0, 100.0, 140.0, a1_m2=1e9, a2_m2=a2, k=1.4, molar_mass=molar_mass)
    assert ideal["approach_factor"] == pytest.approx(1.0, abs=1e-9)
    assert ideal["q_m3s"] == pytest.approx(legacy, rel=1e-9)


def test_approach_factor_matches_its_definition():
    a1, a2, k = 0.9, 0.36, 1.4
    ideal = na.ideal_flow(130.0, 100.0, 140.0, a1, a2, k=k)
    beta4 = (a2 / a1) ** 2
    assert ideal["approach_factor"] == pytest.approx(1 / math.sqrt(1 - beta4 * ideal["ratio"] ** (2 / k)))
    assert ideal["approach_factor"] > 1.0


def test_ideal_flow_is_zero_with_no_pressure_drop():
    assert na.ideal_flow(100.0, 100.0, 140.0, 0.9, 0.36)["q_m3s"] == 0.0


def test_ideal_flow_grows_with_pressure_drop_and_with_temperature():
    base = na.ideal_flow(130.0, 100.0, 140.0, 0.9, 0.36)["q_m3s"]
    assert na.ideal_flow(160.0, 100.0, 140.0, 0.9, 0.36)["q_m3s"] > base
    assert na.ideal_flow(130.0, 100.0, 200.0, 0.9, 0.36)["q_m3s"] > base     # volumetric flow at inlet conditions


def test_mass_flow_is_volume_times_inlet_density():
    ideal = na.ideal_flow(130.0, 100.0, 140.0, 0.9, 0.36, molar_mass=0.0295)
    density = (101325.0 + 130.0) * 0.0295 / (na.R_UNIVERSAL * (140.0 + 273.0))
    assert ideal["mass_flow_kg_s"] == pytest.approx(ideal["q_m3s"] * density)


@pytest.mark.parametrize("p1, p2", [(100.0, 130.0), (-101325.0, 0.0), (0.0, -101325.0)])
def test_ideal_flow_rejects_ratios_with_no_real_result(p1, p2):
    with pytest.raises(ValueError):
        na.ideal_flow(p1, p2, 140.0, 0.9, 0.36)


def test_ideal_flow_rejects_a_throat_not_smaller_than_the_inlet():
    with pytest.raises(ValueError):
        na.ideal_flow(130.0, 100.0, 140.0, 0.36, 0.36)


def test_reynolds_number_scales_with_velocity():
    slow = na.throat_reynolds(2.0, 0.36, 0.85, 140.0)
    fast = na.throat_reynolds(4.0, 0.36, 0.85, 140.0)
    assert fast[0] == pytest.approx(2 * slow[0])
    assert fast[1] == pytest.approx(2 * slow[1])


# ---- geometry -----------------------------------------------------------------------------------------------

def test_inside_area_of_the_straight_square_is_the_outside_size_less_two_walls():
    spec = load_spec()
    side = (spec["size"] - 2 * spec["wall"]) / 1000.0
    assert na.inside_flow_area_m2(spec, 100.0) == pytest.approx(side ** 2, rel=1e-3)


def test_inside_area_in_the_throat_is_the_circle_less_the_wall():
    spec = load_spec()
    inside_d = (na.YAML_THROAT_DIAMETER_MM - 2 * spec["wall"]) / 1000.0
    assert na.inside_flow_area_m2(spec, 3700.0) == pytest.approx(math.pi / 4 * inside_d ** 2, rel=2e-3)


def test_with_throat_outline_changes_only_the_throat_and_not_the_original():
    spec = load_spec()
    changed = na.with_throat_outline(spec, 600.0)
    assert na.inside_flow_area_m2(changed, 3700.0) < na.inside_flow_area_m2(spec, 3700.0)
    assert na.inside_flow_area_m2(changed, 100.0) == na.inside_flow_area_m2(spec, 100.0)
    assert any(s.get("diameter") == na.YAML_THROAT_DIAMETER_MM for s in spec["sections"])


def test_tap_position_along_the_tunnel_uses_the_start_of_the_tunnel():
    assert na.tap_u_mm(load_spec(), TAPS["p1"]) == pytest.approx(3177.0)


def test_tap_outside_the_tunnel_is_rejected():
    with pytest.raises(ValueError):
        na.tap_u_mm(load_spec(), [0.0, START_SCAN_Y - 10.0, 0.0])


def test_load_taps_rejects_a_malformed_file(tmp_path):
    bad = tmp_path / "taps.yaml"
    bad.write_text("p1: [1, 2]\np2: [1, 2, 3]\n", encoding="utf-8")
    with pytest.raises(ValueError):
        na.load_taps(bad)


# ---- the whole analysis -------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def result():
    return na.analyse(taps=TAPS, scan_outline_mm=SCAN_OUTLINE_MM)


def test_owner_throat_is_690_inside(result):
    owner = result["variants"]["owner_690_inside"]
    assert owner["throat_outline_mm"] == pytest.approx(700.0)
    assert owner["throat_inside_diameter_mm"] == pytest.approx(690.0, abs=1.0)
    assert owner["a2_m2"] == pytest.approx(math.pi / 4 * 0.690 ** 2, rel=2e-3)


def test_analysis_has_both_throat_variants_and_the_smaller_one_has_less_area(result):
    owner, scan = result["variants"]["owner_690_inside"], result["variants"]["scan_outline"]
    assert scan["a2_m2"] < owner["a2_m2"]
    assert scan["a1_m2"] == pytest.approx(owner["a1_m2"])           # P1 is upstream of the throat, so the same area
    assert 0 < scan["beta"] < owner["beta"] < 1


def test_lumped_factor_is_nearly_constant_across_the_logged_rows(result):
    # The legacy formula has the same shape as the ideal one, so only the approach factor's slow change shows up.
    for variant in result["variants"].values():
        assert variant["k_lumped_max"] / variant["k_lumped_min"] < 1.01


def test_smaller_throat_gives_a_larger_lumped_factor(result):
    assert result["variants"]["scan_outline"]["k_lumped_mean"] > result["variants"]["owner_690_inside"]["k_lumped_mean"]


def test_report_names_each_variant(result):
    report = na.format_report(result)
    assert "owner_690_inside" in report and "scan_outline" in report and "K = q_logged / Q_ideal" in report
