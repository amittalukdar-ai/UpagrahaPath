"""Pass prediction, live position and Doppler - all done on the laptop.

How it works:
  orbit data (TLE) + SGP4 formula (inside Skyfield) + your station location
  -> when each satellite rises, reaches its highest point and sets.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import numpy as np
from skyfield.api import wgs84

SPEED_OF_LIGHT_KM_S = 299792.458


@dataclass
class Pass:
    norad: int
    name: str
    rise: datetime  # all times are timezone-aware UTC
    culmination: datetime
    set: datetime
    max_elevation: float
    rise_azimuth: float
    set_azimuth: float

    @property
    def duration_min(self) -> float:
        return (self.set - self.rise).total_seconds() / 60.0

    @property
    def key(self) -> str:
        return f"{self.norad}:{self.rise.strftime('%Y%m%d%H%M')}"

    def in_progress(self, now: datetime) -> bool:
        return self.rise <= now <= self.set


@dataclass
class Look:
    elevation: float  # degrees above horizon
    azimuth: float  # degrees clockwise from north
    distance_km: float
    range_rate_km_s: float  # + moving away, - coming closer


class Predictor:
    def __init__(self, ts, store) -> None:
        self.ts = ts
        self.store = store

    @staticmethod
    def station(lat: float, lon: float, alt_m: float):
        return wgs84.latlon(lat, lon, elevation_m=alt_m)

    def passes(self, norads, station, start: datetime, days: float, min_elevation: float) -> list[Pass]:
        """All passes whose highest point is at least min_elevation degrees."""
        t0 = self.ts.from_datetime(start - timedelta(minutes=30))
        t1 = self.ts.from_datetime(start + timedelta(days=days))
        result: list[Pass] = []
        for norad in norads:
            sat = self.store.sats.get(norad)
            if sat is None:
                continue
            try:
                times, events = sat.find_events(station, t0, t1, altitude_degrees=0.0)
            except Exception:
                continue
            diff = sat - station
            rise = None
            culms = []
            for t, e in zip(times, events):
                if e == 0:
                    rise, culms = t, []
                elif e == 1 and rise is not None:
                    culms.append(t)
                elif e == 2 and rise is not None:
                    set_t = t
                    if not culms:
                        culms = [self.ts.tt_jd((rise.tt + set_t.tt) / 2.0)]
                    best_t, best_el = None, -90.0
                    for c in culms:
                        el = diff.at(c).altaz()[0].degrees
                        if el > best_el:
                            best_t, best_el = c, el
                    if best_el >= min_elevation and set_t.utc_datetime() > start:
                        rise_az = diff.at(rise).altaz()[1].degrees
                        set_az = diff.at(set_t).altaz()[1].degrees
                        result.append(
                            Pass(
                                norad=norad,
                                name=self.store.name(norad),
                                rise=rise.utc_datetime(),
                                culmination=best_t.utc_datetime(),
                                set=set_t.utc_datetime(),
                                max_elevation=float(best_el),
                                rise_azimuth=float(rise_az),
                                set_azimuth=float(set_az),
                            )
                        )
                    rise, culms = None, []
        result.sort(key=lambda p: p.rise)
        return result

    def look(self, norad: int, station, when: datetime | None = None) -> Look | None:
        sat = self.store.sats.get(norad)
        if sat is None:
            return None
        t = self.ts.from_datetime(when or datetime.now(timezone.utc))
        topo = (sat - station).at(t)
        alt, az, dist = topo.altaz()
        range_rate = topo.frame_latlon_and_rates(station)[5]
        return Look(float(alt.degrees), float(az.degrees), float(dist.km), float(range_rate.km_per_s))

    def track(self, norad: int, station, p: Pass, step_s: float = 10.0):
        """Samples across a pass for drawing and Doppler.

        Returns a dict of numpy arrays: times (UTC datetimes), elevation,
        azimuth, distance_km, range_rate_km_s.
        """
        sat = self.store.sats.get(norad)
        if sat is None:
            return None
        n = max(2, int((p.set - p.rise).total_seconds() / step_s) + 1)
        t = self.ts.linspace(self.ts.from_datetime(p.rise), self.ts.from_datetime(p.set), n)
        topo = (sat - station).at(t)
        alt, az, dist = topo.altaz()
        range_rate = topo.frame_latlon_and_rates(station)[5]
        return {
            "times": list(t.utc_datetime()),
            "elevation": np.asarray(alt.degrees),
            "azimuth": np.asarray(az.degrees),
            "distance_km": np.asarray(dist.km),
            "range_rate_km_s": np.asarray(range_rate.km_per_s),
        }

    @staticmethod
    def doppler_hz(range_rate_km_s, freq_mhz: float):
        """Doppler shift in Hz: positive while the satellite comes closer."""
        return -np.asarray(range_rate_km_s) / SPEED_OF_LIGHT_KM_S * freq_mhz * 1e6


COMPASS_KEYS = ["dir_N", "dir_NE", "dir_E", "dir_SE", "dir_S", "dir_SW", "dir_W", "dir_NW"]


def compass_key(azimuth_deg: float) -> str:
    return COMPASS_KEYS[int(((azimuth_deg % 360) + 22.5) // 45) % 8]


def quality_key(max_elevation: float) -> str:
    if max_elevation >= 60:
        return "quality_excellent"
    if max_elevation >= 35:
        return "quality_good"
    return "quality_fair"
