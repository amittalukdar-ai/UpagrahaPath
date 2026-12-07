"""Very fast 'where is every satellite right now' for thousands of satellites.

Skyfield is accurate but works one satellite at a time. For the
"Above me now" view we may have 15,000+ satellites, so here we run the
same SGP4 model for all of them at once (sgp4.SatrecArray) and convert the
results to elevation/azimuth for the station. Accuracy is about 0.1°,
which is plenty for counting and drawing.
"""

import math
from datetime import datetime, timezone

import numpy as np
from sgp4.api import SatrecArray, jday

WGS84_A = 6378.137
WGS84_F = 1 / 298.257223563
WGS84_E2 = WGS84_F * (2 - WGS84_F)


def station_ecef(lat_deg: float, lon_deg: float, alt_m: float) -> np.ndarray:
    lat, lon = math.radians(lat_deg), math.radians(lon_deg)
    h = alt_m / 1000.0
    n = WGS84_A / math.sqrt(1 - WGS84_E2 * math.sin(lat) ** 2)
    return np.array([
        (n + h) * math.cos(lat) * math.cos(lon),
        (n + h) * math.cos(lat) * math.sin(lon),
        (n * (1 - WGS84_E2) + h) * math.sin(lat),
    ])


def gmst_radians(jd: float, fr: float) -> float:
    """Greenwich mean sidereal time (IAU 1982, as used with SGP4/TEME)."""
    t = ((jd - 2451545.0) + fr) / 36525.0
    seconds = (67310.54841 + (876600.0 * 3600 + 8640184.812866) * t
               + 0.093104 * t * t - 6.2e-6 * t * t * t)
    return math.radians((seconds % 86400.0) / 240.0)


class FastSky:
    """Holds many satellites and computes all their positions in one go."""

    def __init__(self, satellites) -> None:
        # satellites: list of (norad, name, sgp4 Satrec)
        self.norads = np.array([s[0] for s in satellites], dtype=np.int64)
        self.names = [s[1] for s in satellites]
        self.array = SatrecArray([s[2] for s in satellites]) if satellites else None

    def __len__(self) -> int:
        return len(self.names)

    def look(self, lat: float, lon: float, alt_m: float, when: datetime | None = None):
        """Returns (elevation_deg, azimuth_deg, ok) arrays, one value per satellite."""
        if self.array is None:
            empty = np.zeros(0)
            return empty, empty, np.zeros(0, dtype=bool)
        when = when or datetime.now(timezone.utc)
        jd, fr = jday(when.year, when.month, when.day, when.hour, when.minute,
                      when.second + when.microsecond / 1e6)
        err, r, _v = self.array.sgp4(np.array([jd]), np.array([fr]))
        r = r[:, 0, :]  # (n, 3) km, TEME frame
        ok = (err[:, 0] == 0) & np.all(np.isfinite(r), axis=1)

        # TEME -> Earth-fixed: rotate by Greenwich sidereal time (polar motion ignored).
        th = gmst_radians(jd, fr)
        c, s = math.cos(th), math.sin(th)
        x = c * r[:, 0] + s * r[:, 1]
        y = -s * r[:, 0] + c * r[:, 1]
        z = r[:, 2]

        st = station_ecef(lat, lon, alt_m)
        dx, dy, dz = x - st[0], y - st[1], z - st[2]
        la, lo = math.radians(lat), math.radians(lon)
        east = -math.sin(lo) * dx + math.cos(lo) * dy
        north = (-math.sin(la) * math.cos(lo) * dx - math.sin(la) * math.sin(lo) * dy
                 + math.cos(la) * dz)
        up = math.cos(la) * math.cos(lo) * dx + math.cos(la) * math.sin(lo) * dy + math.sin(la) * dz
        el = np.degrees(np.arctan2(up, np.hypot(east, north)))
        az = np.degrees(np.arctan2(east, north)) % 360.0
        return el, az, ok
