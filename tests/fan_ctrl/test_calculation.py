import csv
import math
from pathlib import Path

import pytest

import config
from calculation import Scaler, MovingAverage, calc_pv
from tools.legacy_flow import legacy_flow
from utils import AttrDict


# ---------------------------------------------------------------------------
# Scaler
# ---------------------------------------------------------------------------

@pytest.fixture()
def scaler():
    return Scaler(raw_min=0, raw_max=6000, eng_min=-250.0, eng_max=250.0)


def test_scaler_to_engineering_at_min(scaler):
    assert scaler.to_engineering(0) == pytest.approx(-250.0)


def test_scaler_to_engineering_at_max(scaler):
    assert scaler.to_engineering(6000) == pytest.approx(250.0)


def test_scaler_to_engineering_at_midpoint(scaler):
    assert scaler.to_engineering(3000) == pytest.approx(0.0)


def test_scaler_to_raw_at_min(scaler):
    assert scaler.to_raw(-250.0) == 0


def test_scaler_to_raw_at_max(scaler):
    assert scaler.to_raw(250.0) == 6000


def test_scaler_round_trip(scaler):
    for raw in (0, 1500, 3000, 4500, 6000):
        eng = scaler.to_engineering(raw)
        assert scaler.to_raw(eng) == raw


def test_scaler_clamp_eng_below_min(scaler):
    assert scaler.clamp_eng(-999.0) == pytest.approx(-250.0)


def test_scaler_clamp_eng_above_max(scaler):
    assert scaler.clamp_eng(999.0) == pytest.approx(250.0)


def test_scaler_clamp_eng_within_range(scaler):
    assert scaler.clamp_eng(100.0) == pytest.approx(100.0)


def test_scaler_clamp_raw_below_min(scaler):
    assert scaler.clamp_raw(-1) == 0


def test_scaler_clamp_raw_above_max(scaler):
    assert scaler.clamp_raw(9999) == 6000


def test_scaler_call_delegates_to_engineering(scaler):
    assert scaler(3000) == scaler.to_engineering(3000)


# ---------------------------------------------------------------------------
# MovingAverage
# ---------------------------------------------------------------------------

def test_moving_average_empty_returns_zero():
    ma = MovingAverage(5)
    assert ma.mean == 0.0


def test_moving_average_single_value():
    ma = MovingAverage(5)
    ma.add(10.0)
    assert ma.mean == pytest.approx(10.0)


def test_moving_average_fills_window():
    ma = MovingAverage(3)
    for v in (1.0, 2.0, 3.0):
        ma.add(v)
    assert ma.mean == pytest.approx(2.0)


def test_moving_average_evicts_oldest():
    ma = MovingAverage(3)
    for v in (1.0, 2.0, 3.0, 4.0):  # 4th add evicts 1.0
        ma.add(v)
    assert ma.mean == pytest.approx(3.0)  # (2+3+4)/3


def test_moving_average_resize_drops_excess():
    ma = MovingAverage(5)
    for v in range(5):
        ma.add(float(v))  # 0,1,2,3,4 → mean=2.0
    ma.resize(2)
    assert len(ma.q) == 2
    assert ma.mean == pytest.approx(3.5)  # last two: 3,4 → (3+4)/2


# ---------------------------------------------------------------------------
# calc_pv: the legacy LabVIEW flow value (golden tests from the old system's own logs)
# ---------------------------------------------------------------------------

GOLDEN_POINTS = Path(__file__).parent / "golden_flow_points.csv"


@pytest.fixture()
def flow_cfg():
    """The config.py defaults, which is what the daemon runs with."""
    return AttrDict({name: default for name, _type, default, _help in config.parameters_definition
                     if name in ("c", "a2", "z", "r", "m", "k")})


def point(p1, p2, t):
    return AttrDict({"p1": p1, "p2": p2, "t": t})


def load_golden_points():
    with open(GOLDEN_POINTS, newline="") as handle:
        return [{k: (v if k == "when" else float(v)) for k, v in row.items()}
                for row in csv.DictReader(handle)]


@pytest.mark.parametrize("row", load_golden_points(), ids=lambda row: row["when"])
def test_calc_pv_matches_the_old_systems_logged_flow(flow_cfg, row):
    """Real minutes from the LabVIEW logs (2021-07 to 2026-08): gauge Pa, deg C, logged Q."""
    result = calc_pv(flow_cfg, point(row["p1_pa"], row["p2_pa"], row["temp_c"]))
    assert result == pytest.approx(row["q_logged"], rel=0.01)    # the logged Q is filtered


@pytest.mark.parametrize("row", load_golden_points(), ids=lambda row: row["when"])
def test_calc_pv_golden_values_do_not_drift(flow_cfg, row):
    """Pins the exact computed value, so any edit to the formula or constants shows up."""
    result = calc_pv(flow_cfg, point(row["p1_pa"], row["p2_pa"], row["temp_c"]))
    assert result == pytest.approx(row["q_calc_pv"], rel=1e-9)


def test_calc_pv_labview_front_panel_example():
    # LV_Flow_calc.vi, 17-03-2026: P1 119.2, P2 87, T 130.383, the screen showed Q Aver 40.3317
    # (a filtered value next to instantaneous pressures, so allow 2 %).
    legacy = AttrDict({"c": 0.7, "a2": 0.6096 ** 2, "z": 0.98128836, "r": 8.3145, "m": 89, "k": 1.4})
    assert calc_pv(legacy, point(119.2, 87.0, 130.383)) == pytest.approx(40.3317, rel=0.02)


def test_calc_pv_agrees_with_the_independent_reconstruction(flow_cfg):
    # tools/legacy_flow.py was written separately, from the fit to the logs.
    for p1, p2, t in ((119.2, 87.0, 130.4), (165.0, 114.4, 137.4), (130.0, 100.0, 150.0)):
        assert calc_pv(flow_cfg, point(p1, p2, t)) == pytest.approx(
            legacy_flow(t, p1, p2, constants={"z": flow_cfg.z, "r": flow_cfg.r}), rel=1e-12)


def test_calc_pv_ratio_is_of_absolute_pressures(flow_cfg):
    # With the 101325 Pa added, the result follows the pressure DROP, not the pressure level:
    # the same 30 Pa across the plate gives nearly the same flow at a different level.
    low = calc_pv(flow_cfg, point(60.0, 30.0, 140.0))
    high = calc_pv(flow_cfg, point(230.0, 200.0, 140.0))
    assert low == pytest.approx(high, rel=0.01)


def test_calc_pv_thousand_multiplies_the_root_and_temperature_is_celsius_plus_273(flow_cfg):
    p1, p2, t = 130.0, 100.0, 150.0
    ratio = (p2 + 101325.0) / (p1 + 101325.0)
    root = math.sqrt((2 * flow_cfg.z * flow_cfg.r * (t + 273) / flow_cfg.m) * (flow_cfg.k / (flow_cfg.k - 1))
                     * (ratio ** (2 / flow_cfg.k) - ratio ** ((flow_cfg.k + 1) / flow_cfg.k)))
    assert calc_pv(flow_cfg, point(p1, p2, t)) == pytest.approx(flow_cfg.c * flow_cfg.a2 * root * 1000)


def test_calc_pv_higher_pressure_drop_gives_higher_flow(flow_cfg):
    assert calc_pv(flow_cfg, point(143.0, 80.0, 140.0)) > calc_pv(flow_cfg, point(143.0, 103.0, 140.0)) > 0


def test_calc_pv_zero_drop_gives_zero_flow(flow_cfg):
    assert calc_pv(flow_cfg, point(100.0, 100.0, 140.0)) == pytest.approx(0.0, abs=1e-9)


def test_calc_pv_works_at_zero_gauge_pressure(flow_cfg):
    # Used to divide by zero (P1 = 0 on the gauge ratio); with absolute pressure it is fine.
    assert calc_pv(flow_cfg, point(0.0, 0.0, 140.0)) == pytest.approx(0.0, abs=1e-9)


def test_calc_pv_raises_where_there_is_no_real_result(flow_cfg):
    with pytest.raises(ValueError):
        calc_pv(flow_cfg, point(100.0, 130.0, 140.0))      # P2 above P1
