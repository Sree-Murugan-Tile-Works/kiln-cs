import math
import config
from collections import deque
from utils import AttrDict


class Scaler:
    """
    Utility class for scaling values between PLC raw range and engineering units.
    """
    def __init__(self, raw_min: int, raw_max: int, eng_min: float, eng_max: float):
        self.raw_min = raw_min
        self.raw_max = raw_max
        self.eng_min = eng_min
        self.eng_max = eng_max

        # Precompute scale factors for speed
        self.raw_span = self.raw_max - self.raw_min
        self.eng_span = self.eng_max - self.eng_min

    def to_engineering(self, raw_value: int) -> float:
        """
        Convert a PLC raw value to engineering units.
        """
        scaled = ((raw_value - self.raw_min) / self.raw_span) * self.eng_span + self.eng_min
        return scaled

    def to_raw(self, eng_value: float) -> int:
        """
        Convert engineering units to PLC raw value.
        Returns integer suitable for writing to PLC.
        """
        scaled = ((eng_value - self.eng_min) / self.eng_span) * self.raw_span + self.raw_min
        return int(round(scaled))

    def clamp_eng(self, value: float) -> float:
        """
        Clamp engineering value within valid engineering range.
        """
        return max(min(value, self.eng_max), self.eng_min)

    def clamp_raw(self, value: int) -> int:
        """
        Clamp raw PLC value within valid raw range.
        """
        return int(max(min(value, self.raw_max), self.raw_min))

    def __call__(self, value: int) -> float:
        return self.to_engineering(value)

    def __repr__(self):
        return (f"Scaler(raw=({self.raw_min},{self.raw_max}), "
                f"eng=({self.eng_min},{self.eng_max}))")


class MovingAverage:
    def __init__(self, size):
        self.q:deque = deque()
        self.window_size = size
        self.sum = 0

    def add(self, e):
        v = float(e)
        self.q.append(v)
        self.sum += v
        if len(self.q) > self.window_size:
            self.sum -= self.q.popleft()

    @property
    def mean(self) -> float:
        if not self.q:
            return 0.0
        return self.sum / len(self.q)

    def resize(self, size):
        self.window_size = size
        while len(self.q) > size:
            self.sum -= self.q.popleft()

    def __str__(self):
        return str(list(self.q))


# The old LabVIEW flow program (VI) added these two constants itself. Found by fitting the
# formula to its logs (2021-07 to 2026-11, 0.18 % rms): see project/kiln-log-data.md section 1.
# They are fixed on purpose: a constant 101325 fits better than the real barometric pressure.
ATMOSPHERE_PA = 101325.0    # added to the gauge P1 and P2 to make them absolute
KELVIN_OFFSET = 273.0       # the legacy program used temperature in deg C plus 273


def calc_pv(cfg, kiln_data):
    """
    The legacy flow value, exactly as the old LabVIEW program computed it. It is not in m3/s.

        Q = C * A2 * sqrt( 2*Z*R*T1/M * k/(k-1) * ( r**(2/k) - r**((k+1)/k) ) ) * 1000
        r = (P2 + 101325) / (P1 + 101325)        T1 = T + 273

    Inputs (``kiln_data``): ``p1`` and ``p2`` are GAUGE pressures in Pa (the transmitters read
    against the room), ``t`` is in DEGREES CELSIUS. The 1000 multiplies the square root.
    Constants ``c, a2, z, r, m, k`` come from ``cfg`` (see ``config.py``).

    Raises ValueError where the formula has no real result, for example P2 above P1.
    """
    c = cfg.c
    a2 = cfg.a2
    z = cfg.z
    r = cfg.r
    m = cfg.m
    k = cfg.k

    t1 = kiln_data.t + KELVIN_OFFSET
    p2by1 = (kiln_data.p2 + ATMOSPHERE_PA) / (kiln_data.p1 + ATMOSPHERE_PA)
    q = c * a2 * math.sqrt(
        (2 * z * r * t1 / m) *
        (k / (k - 1)) *
        ((p2by1 ** (2 / k)) - (p2by1 ** ((k + 1) / k)))) * 1000
    return q


if __name__ == '__main__':
    c = AttrDict({"c": 0.7, "a2": 0.6096 ** 2, "z": 0.98128836, "r": 8.3145, "m": 89, "k": 1.4})
    # LabVIEW front panel, 17-03-2026: P1 119.2 Pa, P2 87 Pa, T 130.383 C, screen showed Q = 40.33
    result = calc_pv(c, AttrDict({"p1": 119.2, "p2": 87.0, "t": 130.383}))
    print(result)
