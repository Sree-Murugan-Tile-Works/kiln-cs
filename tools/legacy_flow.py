"""The legacy LabVIEW flue-flow formula, reconstructed from the old system's logs.

Dev-machine analysis helper: an independent, vectorised (numpy) reference for
``fan-ctrl/calculation.py: calc_pv``. Nothing in the control daemon imports it. Since
2026-12-06 ``calc_pv`` is this same formula, and ``tests/fan_ctrl/test_calculation.py`` checks
the two against each other (see ``project/kiln-log-data.md``).

The formula is the one in the LabVIEW "Configure Formula" dialog (docs/ in the VelKilnMaster
repo, ``LabVIEW Flow Calc Formula.png``)::

    Q = C * A2 * sqrt( 2*Z*R*T1/M * k/(k-1) * ( P2byP1**(2/k) - P2byP1**((k+1)/k) ) ) * 1000

Three things were found by fitting it to the logged flow of July 2021 - 2025 (0.2 % rms error).
``calc_pv`` was written differently until 2026-12-06 and now follows them:

1. ``P2byP1`` is a ratio of **absolute** pressures. The logged p1 and p2 are gauge pressures
   in Pa, so the old system added standard atmosphere (101325 Pa) to each before dividing.
   A constant fits better than the real hourly barometric pressure.
2. ``* 1000`` multiplies the square root (the old ``calc_pv`` put the 1000 inside the root).
3. ``A2`` is 0.6096 ** 2 (0.3716 m^2), the value in ``config.py``; the 0.6096 in the LabVIEW
   notes is the plate-hole size before squaring.

Temperature enters as degrees Celsius plus 273.
"""

from __future__ import annotations

import numpy as np

ATMOSPHERE_PA = 101325.0
KELVIN_OFFSET = 273.0

# Constants as in the LabVIEW formula and VelKilnMaster docs. Z differs in the 5th digit from
# the config.py default (0.981213836); the logs cannot tell the two apart (0.008 % apart).
LEGACY_CONSTANTS = {
    "c": 0.7,
    "a2": 0.6096 ** 2,
    "z": 0.98128836,
    "r": 8.3145,
    "m": 89.0,
    "k": 1.4,
}


def legacy_flow(temp_c, p1_gauge_pa, p2_gauge_pa, *, atmosphere_pa: float = ATMOSPHERE_PA,
                kelvin_offset: float = KELVIN_OFFSET, constants: dict | None = None):
    """Flow as the old LabVIEW VI computed it. Accepts scalars or numpy arrays.

    Returns NaN (not an exception) where the formula has no real result: a pressure ratio
    outside (0, 1], non-positive absolute pressure, or a negative term under the root.
    """
    const = {**LEGACY_CONSTANTS, **(constants or {})}
    temp_c, p1, p2 = (np.asarray(x, dtype=float) for x in (temp_c, p1_gauge_pa, p2_gauge_pa))
    abs1 = p1 + atmosphere_pa
    abs2 = p2 + atmosphere_pa
    k = const["k"]
    with np.errstate(all="ignore"):
        ratio = abs2 / abs1
        spread = ratio ** (2 / k) - ratio ** ((k + 1) / k)
        energy = (2 * const["z"] * const["r"] * (temp_c + kelvin_offset) / const["m"]
                  * (k / (k - 1)) * spread)
        flow = const["c"] * const["a2"] * np.sqrt(energy) * 1000
    invalid = ~((abs1 > 0) & (abs2 > 0) & (ratio <= 1) & (energy >= 0))
    flow = np.where(invalid, np.nan, flow)
    return float(flow) if flow.ndim == 0 else flow
