"""Radius profiles for the axisymmetric (wedge) cases: the validation Venturi and the tunnel's equivalent round nozzle.

Plan: `project/nozzle-cfd-plan.md` steps 3a and 3c. Profiles are [(x_m, radius_m)] breakpoints joined by straight lines.

Validation Venturi (classical Venturi with a machined convergent, ISO 5167-4): convergent 21 degrees (included), cylindrical throat
of length d, divergent 7 to 15 degrees (included; 7.5 used), upstream pressure tap 0.5 D before the convergent, throat tap in the
throat 0.5 d after its start. The published discharge coefficient is 0.995 with a tolerance of 1 % for beta 0.4 to 0.75 and
Re_D 2e5 to 1e6. These values are written from memory of the standard (it is paywalled and not in the repo); check them against
a copy of ISO 5167-4 before quoting the validation as final.

The tunnel's equivalent nozzle keeps the area at every station (a round duct of the same flow area), so it shows the effect of
the area change but not of the square-to-round blend, the offset throat or the step's corners.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from cfd import geometry
from tools import nozzle_analysis as na

VENTURI_C = 0.995            # ISO 5167-4, machined convergent (from memory, see the module docstring)
VENTURI_C_TOLERANCE = 0.01   # +-1 %
CONVERGENT_ANGLE_DEG = 21.0  # included angle
DIVERGENT_ANGLE_DEG = 7.5    # included angle (standard allows 7 to 15)


@dataclass
class Profile:
    """A wedge-case profile with its taps: points are (x, radius), taps are x positions of the wall taps."""
    points: list
    tap1_x: float
    tap2_x: float
    inlet_radius: float
    a1_m2: float
    a2_m2: float
    description: str

    @property
    def inlet_area_m2(self) -> float:
        return math.pi * self.inlet_radius ** 2

    @property
    def hydraulic_diameter_m(self) -> float:
        return 2 * self.inlet_radius

    def radius_at(self, x: float) -> float:
        for (x0, r0), (x1, r1) in zip(self.points, self.points[1:]):
            if x0 <= x <= x1:
                return r0 + (r1 - r0) * (x - x0) / (x1 - x0) if x1 > x0 else r0
        raise ValueError(f"x = {x} is outside the profile")


def venturi_profile(diameter_m: float = 0.2, beta: float = 0.65, upstream_d: float = 5.0, downstream_d: float = 4.0) -> Profile:
    """A classical Venturi of pipe diameter D and ratio beta, with straight pipe before and after."""
    big, small = diameter_m / 2, diameter_m * beta / 2
    convergent = (big - small) / math.tan(math.radians(CONVERGENT_ANGLE_DEG / 2))
    divergent = (big - small) / math.tan(math.radians(DIVERGENT_ANGLE_DEG / 2))
    x1 = upstream_d * diameter_m
    x2 = x1 + convergent
    x3 = x2 + 2 * small                       # throat length = d
    x4 = x3 + divergent
    x5 = x4 + downstream_d * diameter_m
    points = [(0.0, big), (x1, big), (x2, small), (x3, small), (x4, big), (x5, big)]
    return Profile(points, tap1_x=x1 - 0.5 * diameter_m, tap2_x=x2 + small, inlet_radius=big, a1_m2=math.pi * big ** 2,
                   a2_m2=math.pi * small ** 2, description=f"classical Venturi D = {diameter_m * 1000:.0f} mm, beta = {beta}")


def nozzle_profile(spec: dict, taps: dict, throat_inside_mm: float = na.OWNER_THROAT_INSIDE_MM) -> Profile:
    """The tunnel as a round duct with the same flow area at every station (x = distance along the tunnel)."""
    variant = geometry.spec_with_throat(spec, throat_inside_mm)
    points = [(u * geometry.MM, math.sqrt(geometry.inner_polygon(variant, u).area * geometry.MM ** 2 / math.pi))
              for u in geometry.stations_mm(variant)]
    areas = geometry.tap_areas_m2(spec, taps, throat_inside_mm)
    return Profile(points, tap1_x=areas["u1_mm"] * geometry.MM, tap2_x=areas["u2_mm"] * geometry.MM, inlet_radius=points[0][1],
                   a1_m2=areas["a1_m2"], a2_m2=areas["a2_m2"],
                   description=f"equivalent round nozzle of the tunnel, throat {throat_inside_mm:.0f} mm inside")


def wall_tap_point(profile: Profile, x: float, half_angle_deg: float) -> tuple:
    """A point on the wedge's wall face at the middle of the wedge (z = 0) for a tap at x."""
    return (x, profile.radius_at(x) * math.cos(math.radians(half_angle_deg)), 0.0)
