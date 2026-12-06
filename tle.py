"""Orbit data (TLE) - download from CelesTrak, save, and load.

The app works offline with the saved data. Internet is only needed to
refresh it (about once a week is enough).
"""

import os
import time
import urllib.request
from datetime import datetime, timezone

from sgp4.api import Satrec
from skyfield.api import EarthSatellite

from .config import data_dir
from .resources import resource
from .satellites import CURATED

GROUPS = ["stations", "weather", "amateur"]
CELESTRAK_URL = "https://celestrak.org/NORAD/elements/gp.php?GROUP={group}&FORMAT=tle"
USER_AGENT = "JonakiSatelliteTracker/0.1 (educational ground station, Dibrugarh)"

# CelesTrak asks users not to download the same data more than once every 2 hours.
MIN_DOWNLOAD_INTERVAL_S = 2 * 3600


def tle_dir() -> str:
    path = os.path.join(data_dir(), "tle")
    os.makedirs(path, exist_ok=True)
    return path


def download_groups(timeout: float = 30.0) -> dict:
    """Download every group. Returns {group: text}; groups that failed are missing.

    Runs in a background thread - must not touch the user interface.
    """
    results = {}
    for group in GROUPS:
        req = urllib.request.Request(CELESTRAK_URL.format(group=group), headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                text = resp.read().decode("utf-8", errors="replace")
        except Exception:
            continue
        # A valid answer contains TLE line 1 / line 2 records.
        if "\n1 " in text and "\n2 " in text:
            results[group] = text
    return results


class TLEStore:
    def __init__(self, ts) -> None:
        self.ts = ts
        self.sats: dict[int, EarthSatellite] = {}
        self.lines: dict[int, tuple[str, str, str]] = {}  # raw (name, line1, line2), for the TLE lesson
        self.groups: dict[str, set[int]] = {g: set() for g in GROUPS}

    # -- loading -----------------------------------------------------------
    def _parse(self, text: str, group: str | None) -> int:
        lines = [ln.rstrip() for ln in text.splitlines() if ln.strip()]
        count = 0
        i = 0
        while i < len(lines) - 1:
            if lines[i].startswith("1 ") and lines[i + 1].startswith("2 "):
                name, l1, l2 = "", lines[i], lines[i + 1]
                i += 2
            elif i < len(lines) - 2 and lines[i + 1].startswith("1 ") and lines[i + 2].startswith("2 "):
                name, l1, l2 = lines[i].strip(), lines[i + 1], lines[i + 2]
                i += 3
            else:
                i += 1
                continue
            try:
                sat = EarthSatellite(l1, l2, name or None, self.ts)
            except Exception:
                continue
            norad = int(sat.model.satnum)
            old = self.sats.get(norad)
            # Keep whichever copy is newest.
            if old is None or sat.epoch.tt >= old.epoch.tt:
                self.sats[norad] = sat
                self.lines[norad] = (name, l1, l2)
            if group:
                self.groups.setdefault(group, set()).add(norad)
            count += 1
        return count

    def load(self) -> None:
        self.sats.clear()
        self.lines.clear()
        for g in self.groups:
            self.groups[g] = set()
        for group in GROUPS:
            path = os.path.join(tle_dir(), f"{group}.txt")
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as f:
                    self._parse(f.read(), group)
        # Bundled (older) data so the app works on first start without internet.
        missing = [n for n in CURATED if n not in self.sats]
        if missing:
            try:
                with open(resource("data", "fallback_tle.txt"), "r", encoding="utf-8") as f:
                    self._parse(f.read(), None)
            except OSError:
                pass
        for norad, info in CURATED.items():
            if norad in self.sats:
                self.groups.setdefault(info["group"], set()).add(norad)

    def save_downloaded(self, results: dict) -> int:
        for group, text in results.items():
            path = os.path.join(tle_dir(), f"{group}.txt")
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp, path)
        self.load()
        return len(self.sats)

    # -- information ----------------------------------------------------------
    def name(self, norad: int) -> str:
        sat = self.sats.get(norad)
        if sat is not None and sat.name:
            return sat.name
        return CURATED.get(norad, {}).get("name", str(norad))

    def age_days(self, norad: int) -> float | None:
        sat = self.sats.get(norad)
        if sat is None:
            return None
        epoch = sat.epoch.utc_datetime()
        return (datetime.now(timezone.utc) - epoch).total_seconds() / 86400.0

    def oldest_age_days(self, norads) -> float | None:
        ages = [a for a in (self.age_days(n) for n in norads) if a is not None]
        return max(ages) if ages else None


def seconds_since(timestamp: float) -> float:
    return time.time() - float(timestamp or 0)


# ---------------------------------------------------------------------------
# The full list of all active satellites (about 15,000+), used only by the
# "Above me now" view. It is large (about 3 MB), so it is downloaded only
# when the user asks, and at most once a day.
ACTIVE_URL = CELESTRAK_URL.format(group="active")
ACTIVE_MAX_AGE_S = 86400


def active_path() -> str:
    return os.path.join(tle_dir(), "active.txt")


def active_age_days() -> float | None:
    try:
        return (time.time() - os.path.getmtime(active_path())) / 86400.0
    except OSError:
        return None


def download_active(timeout: float = 90.0) -> bool:
    """Download the full active list and save it. Runs in a background thread."""
    req = urllib.request.Request(ACTIVE_URL, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            text = resp.read().decode("utf-8", errors="replace")
    except Exception:
        return False
    if text.count("\n1 ") < 1000:  # not a real catalogue
        return False
    tmp = active_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, active_path())
    return True


def parse_satrecs(text: str) -> list:
    """Fast parser: returns [(norad, name, Satrec), ...]."""
    out = []
    lines = [ln.rstrip() for ln in text.splitlines() if ln.strip()]
    i = 0
    while i < len(lines) - 2:
        if lines[i + 1].startswith("1 ") and lines[i + 2].startswith("2 "):
            try:
                sat = Satrec.twoline2rv(lines[i + 1], lines[i + 2])
                out.append((int(sat.satnum), lines[i].strip(), sat))
            except Exception:
                pass
            i += 3
        else:
            i += 1
    return out


def load_active() -> list:
    try:
        with open(active_path(), "r", encoding="utf-8") as f:
            return parse_satrecs(f.read())
    except OSError:
        return []
