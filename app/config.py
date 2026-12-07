"""User settings and data folders.

Settings live in %APPDATA%\\UpagrahaPath\\settings.json on Windows.
Collected data (observation log, CSV exports) goes to Documents\\UpagrahaPath
so it is easy to find.
"""

import json
import os

from PySide6.QtCore import QStandardPaths

from . import APP_NAME

# Ready-made station locations (latitude °N, longitude °E, height m).
PRESETS = {
    "dibrugarh": (27.4728, 94.9120, 108),
    "tinsukia": (27.4886, 95.3558, 120),
    "jorhat": (26.7509, 94.2037, 116),
    "tezpur": (26.6528, 92.7926, 80),
    "guwahati": (26.1445, 91.7362, 55),
    "silchar": (24.8333, 92.7789, 22),
    "shillong": (25.5788, 91.8933, 1525),
    "itanagar": (27.0844, 93.6053, 320),
}

DEFAULTS = {
    "language": "as",
    "station_name": "UpagrahaPath Ground Station",
    "preset": "dibrugarh",
    "lat": PRESETS["dibrugarh"][0],
    "lon": PRESETS["dibrugarh"][1],
    "alt_m": PRESETS["dibrugarh"][2],
    "min_elevation": 20,
    "days_ahead": 3,
    "alerts_enabled": True,
    "alert_first_min": 60,
    "alert_second_min": 10,
    "alert_sound": True,
    # Meteor-M2 3, Meteor-M2 4, ISS
    "tracked": [57166, 59051, 25544],
    "last_tle_download": 0,
    "tray_hint_shown": False,
    "first_run_done": False,
    "show_tips": True,
    "map_view": "asia",
    # Learning
    "learn_read": [],
    "quiz_ok": [],
    # Receiving with SatDump
    "satdump_path": "",
    "sd_freq": 137.9,
    "sd_pipeline": "72k",
    "sd_gain": 30.0,
    "sd_samplerate": 1024000,
    "sd_bias": False,
    "auto_record": False,
    "auto_min_el": 30,
    "rx_checks": [],
}


def data_dir() -> str:
    root = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
    path = os.path.join(root, APP_NAME)
    os.makedirs(path, exist_ok=True)
    return path


def documents_dir() -> str:
    docs = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
    if not docs:
        docs = os.path.join(os.path.expanduser("~"), "Documents")
    path = os.path.join(docs, APP_NAME)
    os.makedirs(path, exist_ok=True)
    return path


class Settings(dict):
    """A dict that knows how to load and save itself."""

    @property
    def path(self) -> str:
        return os.path.join(data_dir(), "settings.json")

    @classmethod
    def load(cls) -> "Settings":
        s = cls(DEFAULTS)
        try:
            with open(s.path, "r", encoding="utf-8") as f:
                saved = json.load(f)
            for key, value in saved.items():
                if key in DEFAULTS:
                    s[key] = value
        except (OSError, ValueError):
            pass
        return s

    def save(self) -> None:
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(dict(self), f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)
