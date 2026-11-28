"""Geometry helpers.

All simulation maths happens on a flat local grid measured in nautical miles
(x = east, y = north) centred on the airspace centre. Over a ~60 NM radius the
error of this equirectangular projection is far smaller than radar accuracy.
"""
import math

NM_PER_DEG_LAT = 60.0


class Projection:
    def __init__(self, lat0: float, lon0: float):
        self.lat0 = lat0
        self.lon0 = lon0
        self.k = math.cos(math.radians(lat0))

    def to_xy(self, lat: float, lon: float):
        return ((lon - self.lon0) * NM_PER_DEG_LAT * self.k,
                (lat - self.lat0) * NM_PER_DEG_LAT)

    def to_latlon(self, x: float, y: float):
        return (self.lat0 + y / NM_PER_DEG_LAT,
                self.lon0 + x / (NM_PER_DEG_LAT * self.k))


def norm360(a: float) -> float:
    return a % 360.0


def angle_diff(target: float, current: float) -> float:
    """Signed shortest difference target-current in (-180, 180]."""
    d = (target - current + 180.0) % 360.0 - 180.0
    return 180.0 if d == -180.0 else d


def bearing(x1, y1, x2, y2) -> float:
    """True bearing (deg) from point 1 to point 2 on the local grid."""
    return norm360(math.degrees(math.atan2(x2 - x1, y2 - y1)))


def dist(x1, y1, x2, y2) -> float:
    return math.hypot(x2 - x1, y2 - y1)


def move(x, y, hdg_deg, nm):
    r = math.radians(hdg_deg)
    return x + math.sin(r) * nm, y + math.cos(r) * nm


def latlon_dist_nm(lat1, lon1, lat2, lon2) -> float:
    """Great-circle distance (haversine) in NM."""
    r = 3440.065
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))
