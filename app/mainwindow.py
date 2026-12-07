"""The main window: satellite list, passes, sky view, map, 'above me now',
Doppler, receiving with SatDump, pictures, observation log, Learn, settings, alerts."""

import csv
import json
import os
import sys
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone

import numpy as np
from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from skyfield.api import wgs84

from . import APP_VERSION
from . import learn as learn_mod
from .config import PRESETS, data_dir, documents_dir
from .fastsky import FastSky
from .gallery import PicturesTab
from .fmt import direction_text, elev_desc_key, fmt_countdown, fmt_date, fmt_time, local
from .i18n import LANGUAGES, T, tr
from .mapview import VIEWS as MAP_BOUNDS
from .mapview import WorldMap, footprint, subsolar_point
from .onboarding import PassGuideDialog, TourOverlay, WelcomeWizard
from .learn import LC, LearnChips, LearnTab, info_icon, label_with_info, open_concept
from .predict import Predictor, compass_key, quality_key
from .receive import ReceiveTab
from .satellites import CURATED, default_doppler_mhz
from .tle import (MIN_DOWNLOAD_INTERVAL_S, USER_AGENT, active_age_days, download_active, download_groups,
                  load_active, seconds_since)
from .widgets import GREEN, RED, LineChart, SkyChart

SATNOGS_URL = "https://db.satnogs.org/api/transmitters/?satellite__norad_cat_id={norad}&format=json"
AUTO_UPDATE_AFTER_S = 2 * 86400
GROUP_KEYS = ["tracked", "weather", "amateur", "stations", "all"]
PASS_COLS = ["col_satellite", "col_date", "col_rise", "col_max_time", "col_max_el",
             "col_set", "col_duration", "col_direction", "col_quality"]
PASS_TIPS = {"col_rise": "tt_rise", "col_set": "tt_set", "col_max_el": "tt_max_el",
             "col_direction": "tt_direction", "col_quality": "tt_quality"}
DOPPLER_COLS = ["col_time", "col_elevation", "col_azimuth", "col_distance",
                "col_range_rate", "col_doppler", "col_rx_freq"]
LOG_COLS = ["col_logged", "col_satellite", "col_rise", "col_max_el", "col_frequency", "log_result", "col_notes"]
LOG_FIELDS = ["logged_at", "station", "satellite", "norad", "rise_local", "max_elevation",
              "frequency_mhz", "result", "notes"]
PASS_CONCEPTS = {"col_rise": "rise_set", "col_max_time": "max_elevation", "col_max_el": "max_elevation",
                 "col_set": "rise_set", "col_duration": "duration", "col_direction": "azimuth",
                 "col_quality": "quality"}
DOPPLER_CONCEPTS = {"col_elevation": "elevation", "col_azimuth": "azimuth", "col_distance": "range",
                    "col_range_rate": "range_rate", "col_doppler": "doppler", "col_rx_freq": "doppler"}
RESULTS = ["good", "partial", "none"]
MAP_VIEWS = ["world", "asia", "india"]
STARLINK_COLOR = QColor(240, 140, 40)
OTHER_COLOR = QColor(70, 130, 220)
TIP_STYLE = ("QLabel { background: rgba(240, 180, 20, 0.16); border-left: 4px solid #f0b414;"
             " border-radius: 4px; padding: 6px 8px; }")


def apply_font(app: QApplication, lang: str) -> None:
    """Nirmala UI (built into Windows 10/11) draws Assamese and Hindi correctly."""
    font = QFont(app.font())
    if sys.platform.startswith("win"):
        if lang in ("as", "hi"):
            font.setFamilies(["Nirmala UI", "Segoe UI"])
        else:
            font.setFamilies(["Segoe UI", "Nirmala UI"])
    font.setPointSizeF(10)
    app.setFont(font)


def readonly_table(columns: int) -> QTableWidget:
    t = QTableWidget(0, columns)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setAlternatingRowColors(True)
    t.verticalHeader().setVisible(False)
    t.horizontalHeader().setStretchLastSection(True)
    return t


class Bridge(QObject):
    """Carries results from background threads back to the window safely."""

    tle_done = Signal(object)
    freqs_done = Signal(int, object)
    active_done = Signal(bool)


class MainWindow(QMainWindow):
    tle_updated = Signal(bool)

    def __init__(self, app, settings, store, predictor, icon) -> None:
        super().__init__()
        self.app = app
        self.settings = settings
        self.store = store
        self.pred = predictor
        self.icon = icon
        self.setWindowIcon(icon)

        self._binds = []
        self._tips = []
        self.passes = []
        self.current_norad = None
        self.current_pass = None
        self._card_pass = None
        self._last_alert_pass = None
        self.doppler_rows = []
        self.fired = set()
        self._downloading = False
        self._downloading_active = False
        self._active_tried = False
        self._really_quit = False
        self._setting_preset = False
        self._station = None
        self._tour = None
        self._notify_action = None
        learn_mod.MAIN = self
        self.fast_lists = None
        self.fast_all = None
        self._all_starlink = np.zeros(0, dtype=bool)

        self.bridge = Bridge()
        self.bridge.tle_done.connect(self._on_tle_done)
        self.bridge.freqs_done.connect(self._on_freqs_done)
        self.bridge.active_done.connect(self._on_active_done)

        self.freq_cache_path = os.path.join(data_dir(), "frequencies.json")
        self.freq_cache = self._load_json(self.freq_cache_path)
        self.log_path = os.path.join(documents_dir(), "observation_log.csv")
        self.log_rows = self._load_log()

        self._build_ui()
        self._build_tray()
        self._load_settings_into_form()
        self.retranslate()
        self.recompute_passes()
        self.resize(1300, 820)

        self._tick_timer = QTimer(self)
        self._tick_timer.timeout.connect(self._tick)
        self._tick_timer.start(1000)
        self._recalc_timer = QTimer(self)
        self._recalc_timer.timeout.connect(self.recompute_passes)
        self._recalc_timer.start(10 * 60 * 1000)
        self._view_timer = QTimer(self)
        self._view_timer.timeout.connect(self._refresh_views)
        self._view_timer.start(5000)
        QTimer.singleShot(1500, self._maybe_auto_update)
        QTimer.singleShot(2500, self.receive_tab.start_probe)
        QTimer.singleShot(5000, self._show_fact)
        if not self.settings.get("first_run_done"):
            QTimer.singleShot(700, self.open_welcome)

    # ------------------------------------------------------------ helpers
    def bind(self, setter, key: str, **kw) -> None:
        """Remember which text goes where, so the language can change live."""
        self._binds.append((setter, key, kw))

    def _label(self, key: str, wrap: bool = False) -> QLabel:
        lbl = QLabel()
        lbl.setWordWrap(wrap)
        self.bind(lbl.setText, key)
        return lbl

    def _button(self, key: str, slot) -> QPushButton:
        b = QPushButton()
        self.bind(b.setText, key)
        b.clicked.connect(slot)
        return b

    def _tip(self, key: str) -> QLabel:
        lbl = self._label(key, wrap=True)
        lbl.setStyleSheet(TIP_STYLE)
        self._tips.append(lbl)
        return lbl

    @staticmethod
    def _load_json(path: str) -> dict:
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def station(self):
        if self._station is None:
            s = self.settings
            self._station = Predictor.station(float(s["lat"]), float(s["lon"]), float(s["alt_m"]))
        return self._station

    def frequency_for(self, norad: int):
        """(frequency in MHz or None, text to show) for a satellite."""
        info = CURATED.get(norad)
        if info:
            return info["doppler_mhz"], info["freqs"][0]
        lines = self.freq_cache.get(str(norad)) or []
        if lines:
            try:
                return float(lines[0].split()[0]), lines[0]
            except (ValueError, IndexError):
                return None, lines[0]
        return None, tr("freqs_none")

    # ----------------------------------------------------------- build UI
    def _build_ui(self) -> None:
        central = QWidget()
        outer = QVBoxLayout(central)

        top = QHBoxLayout()
        self.title_lbl = self._label("app_title")
        top.addWidget(self.title_lbl)
        top.addStretch(1)
        self.tle_lbl = QLabel()
        top.addWidget(self.tle_lbl)
        self.update_btn = self._button("update_tle", lambda: self.update_tle(manual=True))
        top.addWidget(self.update_btn)
        top.addSpacing(12)
        top.addWidget(self._label("language"))
        self.lang_combo = QComboBox()
        for code, name in LANGUAGES:
            self.lang_combo.addItem(name, code)
        self.lang_combo.setCurrentIndex(max(0, self.lang_combo.findData(self.settings["language"])))
        self.lang_combo.currentIndexChanged.connect(self._on_language)
        top.addWidget(self.lang_combo)
        top.addSpacing(8)
        self.help_btn = QToolButton()
        self.help_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        help_menu = QMenu(self.help_btn)
        for key, slot in (("help_tour", self.start_tour), ("help_guide", self.open_guide_tab),
                          ("help_welcome", self.open_welcome)):
            act = QAction(help_menu)
            self.bind(act.setText, key)
            act.triggered.connect(slot)
            help_menu.addAction(act)
        self.help_btn.setMenu(help_menu)
        self.bind(lambda s: self.help_btn.setText(f"?  {s}"), "help")
        top.addWidget(self.help_btn)
        outer.addLayout(top)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.sat_panel = self._build_sat_panel()
        splitter.addWidget(self.sat_panel)
        self.tabs = QTabWidget()
        self.tab_index = {}
        for i, (name, key, builder) in enumerate([
            ("passes", "tab_passes", self._build_passes_tab),
            ("sky", "tab_sky", self._build_sky_tab),
            ("map", "tab_map", self._build_map_tab),
            ("now", "tab_now", self._build_now_tab),
            ("doppler", "tab_doppler", self._build_doppler_tab),
            ("receive", "tab_receive", self._build_receive_tab),
            ("pictures", "tab_pictures", self._build_pictures_tab),
            ("log", "tab_log", self._build_log_tab),
            ("learn", "tab_learn", self._build_learn_tab),
            ("settings", "tab_settings", self._build_settings_tab),
        ]):
            self.tabs.addTab(builder(), "")
            self.tab_index[name] = i
            self.bind(lambda s, i=i: self.tabs.setTabText(i, s), key)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([280, 1020])
        outer.addWidget(splitter, 1)
        self.setCentralWidget(central)

        # Permanent widget: stays visible even while other status messages show.
        self.next_lbl = QLabel()
        self.statusBar().addPermanentWidget(self.next_lbl)

    def _build_sat_panel(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        self.sat_hdr = self._label("satellites")
        v.addWidget(self.sat_hdr)
        self.group_combo = QComboBox()
        self.group_combo.currentIndexChanged.connect(lambda _i: self.populate_satellites())
        v.addWidget(self.group_combo)
        self.search_edit = QLineEdit()
        self.bind(self.search_edit.setPlaceholderText, "search")
        self.search_edit.textChanged.connect(lambda _t: self.populate_satellites())
        v.addWidget(self.search_edit)
        self.sat_list = QListWidget()
        self.sat_list.itemChanged.connect(self._on_item_changed)
        self.sat_list.currentItemChanged.connect(self._on_sat_selected)
        v.addWidget(self.sat_list, 1)
        v.addWidget(self._tip("track_hint"))
        return w

    def _build_passes_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(self._tip("tip_passes"))

        self.np_card = QFrame()
        self.np_card.setObjectName("npCard")
        self.np_card.setStyleSheet("#npCard { border: 2px solid #2EA043; border-radius: 8px;"
                                   " background: rgba(46, 160, 67, 0.10); }")
        card = QHBoxLayout(self.np_card)
        texts = QVBoxLayout()
        self.np_title = self._label("np_title")
        self.np_line1 = QLabel()
        self.np_line1.setWordWrap(True)
        self.np_line2 = QLabel()
        self.np_line2.setWordWrap(True)
        for lbl in (self.np_title, self.np_line1, self.np_line2):
            texts.addWidget(lbl)
        card.addLayout(texts, 1)
        self.np_btn = self._button("np_how", lambda: self.open_pass_guide(self._card_pass))
        self.np_btn.setMinimumHeight(40)
        card.addWidget(self.np_btn)
        v.addWidget(self.np_card)

        self.station_lbl = QLabel()
        v.addWidget(self.station_lbl)
        self.pass_table = readonly_table(len(PASS_COLS))
        self.pass_table.horizontalHeader().sectionClicked.connect(
            lambda i: self._header_concept(PASS_COLS, PASS_CONCEPTS, i))
        self.pass_table.itemSelectionChanged.connect(self._on_pass_selected)
        self.pass_table.cellDoubleClicked.connect(lambda *_: self.open_pass_guide(self.current_pass))
        v.addWidget(self.pass_table, 1)
        self.no_pass_lbl = self._label("no_passes", wrap=True)
        v.addWidget(self.no_pass_lbl)
        row = QHBoxLayout()
        row.addWidget(self._button("np_how", lambda: self.open_pass_guide(self.current_pass)))
        row.addWidget(self._button("export_csv", self._export_passes))
        row.addWidget(self._button("log_this_pass", lambda: self.tabs.setCurrentIndex(self.tab_index["log"])))
        row.addStretch(1)
        v.addLayout(row)
        v.addWidget(LearnChips(["pass", "max_elevation", "quality", "azimuth"]))
        return w

    def _form_box(self, title_key: str, rows) -> QGroupBox:
        box = QGroupBox()
        self.bind(box.setTitle, title_key)
        form = QFormLayout(box)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        for row in rows:
            key, widget = row[0], row[1]
            cid = row[2] if len(row) > 2 else None
            if key is None:
                form.addRow(widget)
            elif cid:
                form.addRow(label_with_info(self._label(key), cid), widget)
            else:
                form.addRow(self._label(key), widget)
        return box

    @staticmethod
    def _value_label(wrap: bool = False) -> QLabel:
        lbl = QLabel()
        lbl.setWordWrap(wrap)
        lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        return lbl

    def _side_panel(self, boxes) -> QScrollArea:
        panel = QWidget()
        right = QVBoxLayout(panel)
        right.setContentsMargins(0, 0, 0, 0)
        for b in boxes:
            right.addWidget(b)
        right.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(panel)
        scroll.setMinimumWidth(360)
        scroll.setMaximumWidth(480)
        return scroll

    def _build_sky_tab(self) -> QWidget:
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.addWidget(self._tip("tip_sky"))
        h = QHBoxLayout()
        left = QVBoxLayout()
        self.sky = SkyChart()
        left.addWidget(self.sky, 1)
        left.addWidget(self._label("sky_explain", wrap=True))
        left.addWidget(LearnChips(["elevation", "azimuth", "pass"]))
        h.addLayout(left, 3)

        val = self._value_label
        self.si_name, self.si_norad, self.si_desc = val(), val(), val(True)
        self.si_freqs, self.si_age = val(True), val()
        self.lv_status, self.lv_az, self.lv_el, self.lv_dist, self.lv_rr = val(True), val(), val(), val(), val()
        self.pi_rise, self.pi_max, self.pi_set, self.pi_dir, self.pi_dur = val(), val(), val(), val(), val()
        h.addWidget(self._side_panel([
            self._form_box("sat_info", [
                ("col_satellite", self.si_name), ("norad", self.si_norad, "norad"), ("description", self.si_desc),
                ("frequencies", self.si_freqs, "frequency"), ("orbit_age", self.si_age, "tle_age"),
                (None, self._button("get_freqs", self._fetch_freqs))]),
            self._form_box("live_position", [
                ("status", self.lv_status), ("azimuth", self.lv_az, "azimuth"), ("elevation", self.lv_el, "elevation"),
                ("distance", self.lv_dist, "range"), ("range_rate", self.lv_rr, "range_rate")]),
            self._form_box("pass_details", [
                ("col_rise", self.pi_rise, "rise_set"), ("col_max_time", self.pi_max, "max_elevation"),
                ("col_set", self.pi_set, "rise_set"), ("col_direction", self.pi_dir, "azimuth"),
                ("col_duration", self.pi_dur, "duration"),
                (None, self._button("np_how", lambda: self.open_pass_guide(self.current_pass)))]),
        ]), 2)
        outer.addLayout(h, 1)
        return w

    def _build_map_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(self._tip("tip_map"))
        row = QHBoxLayout()
        row.addWidget(self._label("map_view"))
        self.map_combo = QComboBox()
        self.map_combo.currentIndexChanged.connect(self._on_map_view)
        row.addWidget(self.map_combo)
        row.addStretch(1)
        v.addLayout(row)
        self.map_note = self._label("map_offview", wrap=True)
        self.map_note.setStyleSheet(TIP_STYLE)
        self.map_note.hide()
        v.addWidget(self.map_note)
        self.world_map = WorldMap()
        self.world_map.set_view(self.settings.get("map_view", "asia"))
        v.addWidget(self.world_map, 1)
        v.addWidget(self._label("map_legend", wrap=True))
        v.addWidget(LearnChips(["ground_track", "footprint", "terminator"]))
        return w

    def _build_now_tab(self) -> QWidget:
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.addWidget(self._tip("tip_now"))
        h = QHBoxLayout()
        self.now_chart = SkyChart()
        h.addWidget(self.now_chart, 3)
        panel = QWidget()
        v = QVBoxLayout(panel)
        v.setContentsMargins(0, 0, 0, 0)
        self.now_title = QLabel()
        self.now_title.setWordWrap(True)
        self.now_lists = QLabel()
        self.now_lists.setWordWrap(True)
        self.now_tracked = QLabel()
        self.now_tracked.setWordWrap(True)
        self.now_all_btn = self._button("now_all_btn", self._count_all)
        self.now_all_btn.setMinimumHeight(36)
        self.now_all_lbl = QLabel()
        self.now_all_lbl.setWordWrap(True)
        for wdg in (self.now_title, self.now_lists, self.now_tracked, self.now_all_btn, self.now_all_lbl,
                    self._label("now_legend", wrap=True), self._label("now_note", wrap=True),
                    LearnChips(["space_objects", "elevation"])):
            v.addWidget(wdg)
        v.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(panel)
        scroll.setMinimumWidth(340)
        scroll.setMaximumWidth(460)
        h.addWidget(scroll, 2)
        outer.addLayout(h, 1)
        return w

    def _build_doppler_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(self._tip("tip_doppler"))
        v.addWidget(self._label("doppler_explain", wrap=True))
        row = QHBoxLayout()
        row.addWidget(self._label("doppler_freq"))
        self.dop_freq = QDoubleSpinBox()
        self.dop_freq.setDecimals(3)
        self.dop_freq.setRange(1.0, 10000.0)
        self.dop_freq.setValue(137.100)
        row.addWidget(self.dop_freq)
        row.addWidget(self._button("doppler_calc", self._calc_doppler))
        row.addWidget(self._button("export_csv", self._export_doppler))
        row.addStretch(1)
        v.addLayout(row)
        self.dop_summary = QLabel()
        self.dop_summary.setWordWrap(True)
        v.addWidget(self.dop_summary)
        self.dop_chart = LineChart()
        v.addWidget(self.dop_chart, 3)
        self.dop_table = readonly_table(len(DOPPLER_COLS))
        self.dop_table.horizontalHeader().sectionClicked.connect(
            lambda i: self._header_concept(DOPPLER_COLS, DOPPLER_CONCEPTS, i))
        v.addWidget(self.dop_table, 2)
        v.addWidget(LearnChips(["doppler", "range_rate", "frequency"]))
        return w

    def _build_log_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(self._tip("tip_log"))
        v.addWidget(self._label("log_explain", wrap=True))
        self.log_path_lbl = QLabel()
        self.log_path_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.addWidget(self.log_path_lbl)
        self.log_pass_lbl = QLabel()
        v.addWidget(self.log_pass_lbl)
        row = QHBoxLayout()
        row.addWidget(self._label("log_result"))
        self.result_combo = QComboBox()
        row.addWidget(self.result_combo)
        row.addWidget(self._label("log_notes"))
        self.notes_edit = QLineEdit()
        self.bind(self.notes_edit.setPlaceholderText, "log_notes_hint")
        row.addWidget(self.notes_edit, 1)
        row.addWidget(self._button("log_add", self._add_log))
        v.addLayout(row)
        self.log_table = readonly_table(len(LOG_COLS))
        v.addWidget(self.log_table, 1)
        row2 = QHBoxLayout()
        row2.addWidget(self._button("log_delete", self._delete_log))
        row2.addWidget(self._button("open_folder", lambda: self._open_folder(documents_dir())))
        row2.addStretch(1)
        v.addLayout(row2)
        return w

    def _build_receive_tab(self) -> QWidget:
        self.receive_tab = ReceiveTab(self)
        return self.receive_tab

    def _build_pictures_tab(self) -> QWidget:
        self.pictures_tab = PicturesTab(self)
        return self.pictures_tab

    def _build_learn_tab(self) -> QWidget:
        self.learn_tab = LearnTab(self)
        self.guide_browser = self.learn_tab.guide_browser
        return self.learn_tab

    def _build_settings_tab(self) -> QWidget:
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.addWidget(self._tip("tip_settings"))

        self.st_name = QLineEdit()
        self.st_preset = QComboBox()
        self.st_preset.currentIndexChanged.connect(self._on_preset)
        self.st_lat = QDoubleSpinBox()
        self.st_lat.setRange(-90, 90)
        self.st_lat.setDecimals(4)
        self.st_lon = QDoubleSpinBox()
        self.st_lon.setRange(-180, 180)
        self.st_lon.setDecimals(4)
        self.st_alt = QSpinBox()
        self.st_alt.setRange(-100, 9000)
        for spin in (self.st_lat, self.st_lon, self.st_alt):
            spin.valueChanged.connect(self._on_coords_edited)
        v.addWidget(self._form_box("settings_station", [
            ("station_name", self.st_name), ("preset", self.st_preset), ("latitude", self.st_lat, "coordinates"),
            ("longitude", self.st_lon, "coordinates"), ("altitude", self.st_alt, "coordinates")]))

        self.st_minel = QSpinBox()
        self.st_minel.setRange(0, 80)
        self.st_days = QSpinBox()
        self.st_days.setRange(1, 10)
        v.addWidget(self._form_box("settings_prediction", [("min_elev", self.st_minel, "min_elevation"), ("days_ahead", self.st_days)]))

        self.st_alerts = QCheckBox()
        self.bind(self.st_alerts.setText, "alerts_enabled")
        self.st_first = QSpinBox()
        self.st_first.setRange(0, 240)
        self.st_second = QSpinBox()
        self.st_second.setRange(0, 120)
        self.st_sound = QCheckBox()
        self.bind(self.st_sound.setText, "alert_sound")
        self.st_tips = QCheckBox()
        self.bind(self.st_tips.setText, "show_tips")
        test_btn = self._button("test_alert", lambda: self.notify(tr("app_title"), tr("alert_test_body")))
        v.addWidget(self._form_box("settings_alerts", [
            (None, self.st_alerts), ("alert_first", self.st_first), ("alert_second", self.st_second),
            (None, self.st_sound), (None, test_btn)]))
        v.addWidget(self._form_box("help", [(None, self.st_tips)]))

        row = QHBoxLayout()
        row.addWidget(self._button("save", self._save_settings))
        row.addStretch(1)
        v.addLayout(row)

        self.data_lbl = QLabel()
        self.data_lbl.setWordWrap(True)
        self.data_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.about_lbl = QLabel()
        self.about_lbl.setWordWrap(True)
        open_btn = self._button("open_folder", lambda: self._open_folder(documents_dir()))
        v.addWidget(self._form_box("about", [(None, self.about_lbl), (None, self.data_lbl), (None, open_btn)]))
        v.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(inner)
        return scroll

    def _build_tray(self) -> None:
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(self.icon, self)
        menu = QMenu(self)
        act_show = QAction(menu)
        self.bind(act_show.setText, "tray_show")
        act_show.triggered.connect(self._show_window)
        act_quit = QAction(menu)
        self.bind(act_quit.setText, "tray_quit")
        act_quit.triggered.connect(self._quit)
        menu.addAction(act_show)
        menu.addSeparator()
        menu.addAction(act_quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.messageClicked.connect(self._on_message_clicked)
        self.tray.show()

    # ------------------------------------------------------- translation
    def retranslate(self) -> None:
        for setter, key, kw in self._binds:
            setter(tr(key, **kw))
        self.setWindowTitle(tr("app_title"))

        base = QFont(self.app.font())
        title_font = QFont(base)
        title_font.setPointSizeF(base.pointSizeF() + 5)
        title_font.setBold(True)
        self.title_lbl.setFont(title_font)
        bold = QFont(base)
        bold.setBold(True)
        big = QFont(bold)
        big.setPointSizeF(base.pointSizeF() + 2)
        for lbl in (self.sat_hdr, self.log_pass_lbl, self.next_lbl, self.np_title, self.now_title):
            lbl.setFont(bold)
        self.np_line1.setFont(big)

        self._fill_combo(self.group_combo, [(tr(f"group_{k}"), k) for k in GROUP_KEYS])
        self._fill_combo(self.result_combo, [(tr(f"result_{k}"), k) for k in RESULTS])
        self._fill_combo(self.st_preset, [(tr(f"city_{k}"), k) for k in PRESETS] + [(tr("custom"), "custom")],
                         self.settings.get("preset", "custom"))
        self._fill_combo(self.map_combo, [(tr(f"map_{k}"), k) for k in MAP_VIEWS], self.world_map.view)

        self.pass_table.setHorizontalHeaderLabels([tr(k) for k in PASS_COLS])
        self._header_icons(self.pass_table, PASS_COLS, PASS_CONCEPTS)
        self.dop_table.setHorizontalHeaderLabels([tr(k) for k in DOPPLER_COLS])
        self._header_icons(self.dop_table, DOPPLER_COLS, DOPPLER_CONCEPTS)
        self.log_table.setHorizontalHeaderLabels([tr(k) for k in LOG_COLS])

        for chart in (self.sky, self.now_chart):
            chart.labels = {d: tr(f"dir_{d}") for d in ("N", "E", "S", "W")}
        self.sky.placeholder = tr("sky_no_pass")
        self.sky.update()

        self.log_path_lbl.setText(tr("log_file", path=self.log_path))
        self.data_lbl.setText(tr("data_folder", path=documents_dir()))
        self.about_lbl.setText(tr("about_text", version=APP_VERSION))
        self.learn_tab.retranslate()
        self.receive_tab.retranslate()
        self.pictures_tab.retranslate()
        learn_mod.retranslate_all()
        self._apply_tips()

        self.populate_satellites()
        self.fill_pass_table()
        self._fill_log_table()
        self._update_station_line()
        self._update_tle_label()
        self._show_sat_info()
        self._show_pass_details()
        if self.doppler_rows:
            self._calc_doppler()
        self._tick()
        self._refresh_views(force=True)

    @staticmethod
    def _fill_combo(combo: QComboBox, items, select=None) -> None:
        current = select if select is not None else combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        for text, data in items:
            combo.addItem(text, data)
        idx = combo.findData(current)
        combo.setCurrentIndex(idx if idx >= 0 else 0)
        combo.blockSignals(False)

    def _on_language(self, index: int) -> None:
        code = self.lang_combo.itemData(index)
        self.settings["language"] = code
        self.settings.save()
        T.set_language(code)
        apply_font(self.app, code)
        self.statusBar().clearMessage()
        self.retranslate()

    def set_language(self, code: str) -> None:
        idx = self.lang_combo.findData(code)
        if idx >= 0 and idx != self.lang_combo.currentIndex():
            self.lang_combo.setCurrentIndex(idx)

    def _apply_tips(self) -> None:
        show = bool(self.settings.get("show_tips", True))
        for lbl in self._tips:
            lbl.setVisible(show)

    def _header_icons(self, table, cols, concepts) -> None:
        for i, key in enumerate(cols):
            item = table.horizontalHeaderItem(i)
            if item is None:
                continue
            cid = concepts.get(key)
            if cid:
                item.setIcon(info_icon(14))
                tip = tr(PASS_TIPS[key]) if key in PASS_TIPS else LC.concept(cid)["s"]
                item.setToolTip(f"{tip}\n{tr('ln_click_more')}")

    def _header_concept(self, cols, concepts, index: int) -> None:
        if 0 <= index < len(cols) and cols[index] in concepts:
            open_concept(concepts[cols[index]], self)

    def go_tab(self, name: str) -> None:
        self._show_window()
        if name in self.tab_index:
            self.tabs.setCurrentIndex(self.tab_index[name])

    def open_lesson_for(self, cid: str) -> None:
        self.go_tab("learn")
        self.learn_tab.open_concept(cid)

    def _show_fact(self) -> None:
        fact = self.learn_tab.random_fact()
        if fact:
            self.statusBar().showMessage(f"💡 {tr('ln_fact_title')} {fact}", 25000)

    def add_auto_log(self, p, freq_mhz: float, result: str, notes: str) -> None:
        """An observation-log line written by the Receive tab after a recording."""
        self.log_rows.append({
            "logged_at": datetime.now().astimezone().strftime("%Y-%m-%d %H:%M"),
            "station": self.settings["station_name"],
            "satellite": p.name,
            "norad": p.norad,
            "rise_local": local(p.rise).strftime("%Y-%m-%d %H:%M"),
            "max_elevation": f"{p.max_elevation:.0f}",
            "frequency_mhz": f"{freq_mhz:.3f}",
            "result": result,
            "notes": notes,
        })
        try:
            self._save_log()
        except OSError:
            pass
        self._fill_log_table()

    # ------------------------------------------------------ beginner help
    def open_welcome(self) -> None:
        self._show_window()
        WelcomeWizard(self).exec()

    def open_guide_tab(self) -> None:
        self.go_tab("learn")
        self.learn_tab.show_chapter(0)

    def open_pass_guide(self, p) -> None:
        if p is None:
            QMessageBox.information(self, tr("app_title"), tr("select_pass_first"))
            return
        PassGuideDialog(self, p).exec()

    def start_tour(self) -> None:
        if self._tour is not None:
            return
        self._show_window()
        ti = self.tab_index

        def go(name):
            return lambda: self.tabs.setCurrentIndex(ti[name])

        def page(name):
            return lambda: self.tabs.widget(ti[name])

        steps = [
            (None, "tour_welcome", None),
            (lambda: self.lang_combo, "tour_language", None),
            (lambda: self.update_btn, "tour_update", None),
            (lambda: self.sat_panel, "tour_satlist", None),
            (lambda: self.np_card, "tour_nextpass", go("passes")),
            (lambda: self.pass_table, "tour_passes", go("passes")),
            (page("sky"), "tour_sky", go("sky")),
            (page("map"), "tour_map", go("map")),
            (page("now"), "tour_now", go("now")),
            (page("doppler"), "tour_doppler", go("doppler")),
            (page("receive"), "tour_receive", go("receive")),
            (page("pictures"), "tour_pictures", go("pictures")),
            (page("log"), "tour_log", go("log")),
            (page("learn"), "tour_learn", go("learn")),
            (page("settings"), "tour_settings", go("settings")),
            (lambda: self.next_lbl, "tour_status", go("passes")),
            (lambda: self.help_btn, "tour_help", None),
        ]
        self._tour = TourOverlay(self, steps)
        self._tour.start()

    def select_pass(self, p) -> None:
        for r, q in enumerate(self.passes):
            if q.key == p.key:
                self.pass_table.selectRow(r)
                return

    def next_good_pass(self, now: datetime):
        upcoming = [p for p in self.passes if p.set > now]
        for p in upcoming:
            if p.max_elevation >= 35:
                return p
        return upcoming[0] if upcoming else None

    def _update_next_card(self, now: datetime) -> None:
        p = self.next_good_pass(now)
        self._card_pass = p
        self.np_btn.setEnabled(p is not None)
        if p is None:
            self.np_line1.setText(tr("np_none"))
            self.np_line2.setText("")
            return
        if p.in_progress(now):
            self.np_line1.setText(tr("np_now", sat=p.name))
        else:
            self.np_line1.setText(tr("np_when", sat=p.name, when=f"{fmt_date(p.rise)} {fmt_time(p.rise)}",
                                     time=fmt_countdown((p.rise - now).total_seconds())))
        self.np_line2.setText(tr("np_details", desc=tr(elev_desc_key(p.max_elevation)),
                                 el=f"{p.max_elevation:.0f}", dir=direction_text(p),
                                 dur=tr("minutes_short", m=f"{p.duration_min:.0f}")))

    # -------------------------------------------------------- satellites
    def populate_satellites(self) -> None:
        group = self.group_combo.currentData() or "tracked"
        query = self.search_edit.text().strip().lower()
        tracked = set(int(n) for n in self.settings["tracked"])
        if group == "tracked":
            norads = set(tracked)
        elif group == "all":
            norads = set(self.store.sats) | set(CURATED)
        else:
            norads = set(self.store.groups.get(group, set()))
            norads |= {n for n, info in CURATED.items() if info["group"] == group}
        ordered = sorted(norads, key=lambda n: (0 if n in CURATED else 1, self.store.name(n).lower()))

        self.sat_list.blockSignals(True)
        self.sat_list.clear()
        for n in ordered:
            name = self.store.name(n)
            if query and query not in name.lower() and query != str(n):
                continue
            label = name if n in self.store.sats else f"{name}  ({tr('no_orbit_data')})"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, n)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if n in tracked else Qt.CheckState.Unchecked)
            if n in CURATED:
                f = item.font()
                f.setBold(True)
                item.setFont(f)
            self.sat_list.addItem(item)
            if n == self.current_norad:
                self.sat_list.setCurrentItem(item)
        self.sat_list.blockSignals(False)

    def _on_item_changed(self, item: QListWidgetItem) -> None:
        norad = int(item.data(Qt.ItemDataRole.UserRole))
        tracked = [int(n) for n in self.settings["tracked"]]
        if item.checkState() == Qt.CheckState.Checked and norad not in tracked:
            tracked.append(norad)
        elif item.checkState() == Qt.CheckState.Unchecked and norad in tracked:
            tracked.remove(norad)
        self.settings["tracked"] = tracked
        self.settings.save()
        self.recompute_passes()
        if self.group_combo.currentData() == "tracked":
            QTimer.singleShot(0, self.populate_satellites)

    def _on_sat_selected(self, current, _previous) -> None:
        if current is None:
            return
        norad = int(current.data(Qt.ItemDataRole.UserRole))
        if norad == self.current_norad:
            return
        self.current_norad = norad
        self.dop_freq.setValue(default_doppler_mhz(norad))
        if self.current_pass is None or self.current_pass.norad != norad:
            self.sky.set_track([], "")
        self._show_sat_info()
        self._tick()
        self._refresh_views(force=True)

    def _show_sat_info(self) -> None:
        n = self.current_norad
        if n is None:
            for lbl in (self.si_name, self.si_norad, self.si_desc, self.si_freqs, self.si_age):
                lbl.setText("-")
            return
        self.si_name.setText(self.store.name(n))
        self.si_norad.setText(str(n))
        info = CURATED.get(n)
        self.si_desc.setText(tr(info["desc"]) if info else tr("desc_generic"))
        freqs = list(info["freqs"]) if info else []
        for line in self.freq_cache.get(str(n), []):
            if line not in freqs:
                freqs.append(line)
        self.si_freqs.setText("\n".join(freqs) if freqs else tr("freqs_none"))
        age = self.store.age_days(n)
        self.si_age.setText(tr("days_value", days=f"{age:.0f}") if age is not None else tr("no_orbit_data"))

    def _fetch_freqs(self) -> None:
        norad = self.current_norad
        if norad is None:
            return
        self.si_freqs.setText(tr("freqs_loading"))

        def work():
            try:
                req = urllib.request.Request(SATNOGS_URL.format(norad=norad), headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(req, timeout=20) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                lines = []
                for t in data:
                    if not t.get("alive", True) or t.get("status", "active") != "active":
                        continue
                    freq = t.get("downlink_low")
                    if not freq:
                        continue
                    line = f"{freq / 1e6:.3f} MHz  {t.get('mode') or ''}".rstrip()
                    if t.get("description"):
                        line += f" - {t['description']}"
                    lines.append(line)
                result = lines[:12]
            except Exception:
                result = None
            self.bridge.freqs_done.emit(norad, result)

        threading.Thread(target=work, daemon=True).start()

    def _on_freqs_done(self, norad: int, lines) -> None:
        if lines is None:
            if norad == self.current_norad:
                self.si_freqs.setText(tr("freqs_fail"))
            return
        self.freq_cache[str(norad)] = lines
        try:
            with open(self.freq_cache_path, "w", encoding="utf-8") as f:
                json.dump(self.freq_cache, f, ensure_ascii=False, indent=1)
        except OSError:
            pass
        if norad == self.current_norad:
            self._show_sat_info()

    # ------------------------------------------------------------ passes
    def recompute_passes(self) -> None:
        self.statusBar().showMessage(tr("calculating"))
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            s = self.settings
            self.passes = self.pred.passes(
                [int(n) for n in s["tracked"]], self.station(), datetime.now(timezone.utc),
                float(s["days_ahead"]), float(s["min_elevation"]))
        finally:
            QApplication.restoreOverrideCursor()
        self.fill_pass_table()
        self._update_station_line()
        self._update_tle_label()
        self._update_next_card(datetime.now(timezone.utc))
        self.receive_tab.refresh_passes()
        self.statusBar().showMessage(tr("ready"), 3000)

    def fill_pass_table(self) -> None:
        now = datetime.now(timezone.utc)
        self.passes = [p for p in self.passes if p.set > now]
        t = self.pass_table
        t.blockSignals(True)
        t.setRowCount(len(self.passes))
        highlight = QColor(GREEN)
        highlight.setAlpha(60)
        select_row = -1
        for r, p in enumerate(self.passes):
            values = [
                p.name, fmt_date(p.rise), fmt_time(p.rise), fmt_time(p.culmination),
                f"{p.max_elevation:.0f}°", fmt_time(p.set), tr("minutes_short", m=f"{p.duration_min:.0f}"),
                direction_text(p), tr(quality_key(p.max_elevation)),
            ]
            for c, value in enumerate(values):
                item = QTableWidgetItem(value)
                if p.in_progress(now):
                    item.setBackground(highlight)
                if p.max_elevation >= 60:
                    f = item.font()
                    f.setBold(True)
                    item.setFont(f)
                t.setItem(r, c, item)
            if self.current_pass is not None and p.key == self.current_pass.key:
                select_row = r
        if select_row >= 0:
            t.selectRow(select_row)
        t.blockSignals(False)
        t.resizeColumnsToContents()
        t.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self.no_pass_lbl.setVisible(not self.passes)

    def _on_pass_selected(self) -> None:
        rows = self.pass_table.selectionModel().selectedRows()
        if not rows:
            return
        r = rows[0].row()
        if r >= len(self.passes):
            return
        p = self.passes[r]
        changed_sat = p.norad != self.current_norad
        self.current_pass = p
        self.current_norad = p.norad
        if changed_sat:
            self.dop_freq.setValue(default_doppler_mhz(p.norad))
        track = self.pred.track(p.norad, self.station(), p, step_s=10)
        if track is not None:
            self.sky.set_track(list(zip(track["elevation"], track["azimuth"])),
                               f"{p.name}  ·  {fmt_date(p.rise)} {fmt_time(p.rise)}")
        self._show_sat_info()
        self._show_pass_details()
        self.doppler_rows = []
        self.dop_table.setRowCount(0)
        self.dop_chart.set_data([], [], "", "")
        self.dop_summary.setText("")
        self._tick()

    def _show_pass_details(self) -> None:
        p = self.current_pass
        if p is None:
            for lbl in (self.pi_rise, self.pi_max, self.pi_set, self.pi_dir, self.pi_dur):
                lbl.setText("-")
            self.log_pass_lbl.setText(tr("select_pass_first"))
            return
        self.pi_rise.setText(f"{fmt_date(p.rise)} {fmt_time(p.rise)}")
        self.pi_max.setText(f"{fmt_time(p.culmination)}  ({p.max_elevation:.0f}°)")
        self.pi_set.setText(fmt_time(p.set))
        self.pi_dir.setText(direction_text(p))
        self.pi_dur.setText(tr("minutes_short", m=f"{p.duration_min:.0f}"))
        self.log_pass_lbl.setText(
            f"{p.name}  ·  {fmt_date(p.rise)} {fmt_time(p.rise)}  ·  {p.max_elevation:.0f}°  ·  {direction_text(p)}")
        if self.sky.track:
            self.sky.title = f"{p.name}  ·  {fmt_date(p.rise)} {fmt_time(p.rise)}"
            self.sky.update()

    def _update_station_line(self) -> None:
        s = self.settings
        self.station_lbl.setText(tr("station_line", name=s["station_name"], lat=f"{float(s['lat']):.4f}",
                                    lon=f"{float(s['lon']):.4f}", minel=s["min_elevation"]))

    def _export_passes(self) -> None:
        if not self.passes:
            return
        default = os.path.join(documents_dir(), f"passes_{datetime.now():%Y%m%d_%H%M}.csv")
        path, _ = QFileDialog.getSaveFileName(self, tr("export_csv"), default, "CSV (*.csv)")
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["satellite", "norad", "rise_local", "highest_local", "set_local", "max_elevation_deg",
                        "duration_min", "rise_azimuth_deg", "set_azimuth_deg", "station", "lat", "lon"])
            for p in self.passes:
                w.writerow([p.name, p.norad, local(p.rise).strftime("%Y-%m-%d %H:%M:%S"),
                            local(p.culmination).strftime("%Y-%m-%d %H:%M:%S"),
                            local(p.set).strftime("%Y-%m-%d %H:%M:%S"), f"{p.max_elevation:.1f}",
                            f"{p.duration_min:.1f}", f"{p.rise_azimuth:.1f}", f"{p.set_azimuth:.1f}",
                            self.settings["station_name"], self.settings["lat"], self.settings["lon"]])
        self.statusBar().showMessage(tr("export_done", path=path), 8000)

    # --------------------------------------------------------------- map
    def _on_map_view(self, _index: int) -> None:
        view = self.map_combo.currentData()
        if view:
            self.world_map.set_view(view)
            self.settings["map_view"] = view
            self.settings.save()

    def _refresh_map(self) -> None:
        now = datetime.now(timezone.utc)
        ts = self.pred.ts
        t = ts.from_datetime(now)
        tracked = [int(n) for n in self.settings["tracked"] if int(n) in self.store.sats]
        sel = self.current_norad if self.current_norad in self.store.sats else (tracked[0] if tracked else None)
        sats = []
        for n in dict.fromkeys(tracked + ([sel] if sel is not None else [])):
            lat, lon = wgs84.latlon_of(self.store.sats[n].at(t))
            sats.append((lat.degrees, lon.degrees, self.store.name(n), n == sel))
        past, future, foot = [], [], []
        if sel is not None:
            sat = self.store.sats[sel]
            times = ts.linspace(ts.from_datetime(now - timedelta(minutes=15)),
                                ts.from_datetime(now + timedelta(minutes=100)), 231)
            la, lo = wgs84.latlon_of(sat.at(times))
            pts = list(zip(la.degrees, lo.degrees))
            past, future = pts[:31], pts[30:]
            g = sat.at(t)
            lat, lon = wgs84.latlon_of(g)
            foot = footprint(lat.degrees, lon.degrees, wgs84.height_of(g).km)
        s = self.settings
        self.world_map.set_data((float(s["lat"]), float(s["lon"]), s["station_name"]), sats, past, future, foot,
                                subsolar_point(now))
        # Beginners may see an empty map when every satellite is over another part of the world.
        west, east, south, north = MAP_BOUNDS[self.world_map.view]
        in_view = any(west <= lo <= east and south <= la <= north for la, lo, _n, _s in sats)
        self.map_note.setVisible(bool(sats) and not in_view)

    # ---------------------------------------------------- above me now
    def _count_all(self) -> None:
        age = active_age_days()
        if age is not None and age < 1.0:
            self._load_active()
            return
        if self._downloading_active:
            return
        self._downloading_active = True
        self.now_all_btn.setEnabled(False)
        self.now_all_lbl.setText(tr("now_all_loading"))
        threading.Thread(target=lambda: self.bridge.active_done.emit(download_active()), daemon=True).start()

    def _on_active_done(self, ok: bool) -> None:
        self._downloading_active = False
        self.now_all_btn.setEnabled(True)
        if not ok:
            self.now_all_lbl.setText(tr("now_all_fail"))
            if active_age_days() is not None and self.fast_all is None:
                self._load_active()
            return
        self._load_active()

    def _load_active(self) -> None:
        sats = load_active()
        if not sats:
            return
        self.fast_all = FastSky(sats)
        self._all_starlink = np.array([name.upper().startswith("STARLINK") for _n, name, _s in sats])
        self._refresh_now()

    def _refresh_now(self) -> None:
        s = self.settings
        lat, lon, alt = float(s["lat"]), float(s["lon"]), float(s["alt_m"])
        if self.fast_lists is None:
            self.fast_lists = FastSky([(n, self.store.name(n), sat.model) for n, sat in self.store.sats.items()])
        el, az, ok = self.fast_lists.look(lat, lon, alt)
        above = ok & (el > 0)
        tracked = set(int(n) for n in s["tracked"])
        dots = []
        if self.fast_all is not None and len(self.fast_all):
            el2, az2, ok2 = self.fast_all.look(lat, lon, alt)
            up = ok2 & (el2 > 0)
            for i in np.nonzero(up)[0]:
                dots.append((el2[i], az2[i], 2.5, STARLINK_COLOR if self._all_starlink[i] else OTHER_COLOR, None))
            n_up = int(up.sum())
            n_star = int((up & self._all_starlink).sum())
            text = tr("now_all_result", above=n_up, total=len(self.fast_all), high=int((ok2 & (el2 > 30)).sum()),
                      starlink=n_star, others=n_up - n_star)
            age = active_age_days()
            if age is not None:
                text += "\n" + tr("now_all_age", days=f"{age:.0f}")
            if not self._downloading_active:
                self.now_all_lbl.setText(text)
        else:
            for i in np.nonzero(above)[0]:
                if int(self.fast_lists.norads[i]) not in tracked:
                    dots.append((el[i], az[i], 3, OTHER_COLOR, None))
        names = []
        for i in np.nonzero(above)[0]:
            if int(self.fast_lists.norads[i]) in tracked:
                dots.append((el[i], az[i], 7, GREEN, self.fast_lists.names[i]))
                names.append(f"{self.fast_lists.names[i]} ({el[i]:.0f}°)")
        self.now_chart.set_dots(dots)
        self.now_title.setText(tr("now_title", name=s["station_name"]))
        self.now_lists.setText(tr("now_lists", above=int(above.sum()), total=len(self.fast_lists)))
        self.now_tracked.setText(tr("now_tracked", list=", ".join(names)) if names else tr("now_tracked_none"))

    def _on_tab_changed(self, _index: int) -> None:
        self._refresh_views(force=True)

    def _refresh_views(self, force: bool = False) -> None:
        if not force and not self.isVisible():
            return
        idx = self.tabs.currentIndex()
        if idx == self.tab_index["map"]:
            self._refresh_map()
        elif idx == self.tab_index["now"]:
            if self.fast_all is None and not self._active_tried:
                self._active_tried = True
                if active_age_days() is not None:
                    self._load_active()
                    return
            self._refresh_now()

    # ----------------------------------------------------------- doppler
    def _calc_doppler(self) -> None:
        p = self.current_pass
        if p is None:
            QMessageBox.information(self, tr("app_title"), tr("select_pass_first"))
            return
        track = self.pred.track(p.norad, self.station(), p, step_s=10)
        if track is None:
            return
        f_mhz = self.dop_freq.value()
        dop = Predictor.doppler_hz(track["range_rate_km_s"], f_mhz)
        self.doppler_rows = []
        for i, t in enumerate(track["times"]):
            self.doppler_rows.append((
                t, float(track["elevation"][i]), float(track["azimuth"][i]), float(track["distance_km"][i]),
                float(track["range_rate_km_s"][i]), float(dop[i]), f_mhz + float(dop[i]) / 1e6))
        xs = [(row[0] - p.rise).total_seconds() / 60.0 for row in self.doppler_rows]
        ys = [row[5] / 1000.0 for row in self.doppler_rows]
        self.dop_chart.set_data(xs, ys, tr("doppler_chart_x"), tr("doppler_chart_y"))
        self.dop_summary.setText(tr("doppler_summary", sat=p.name, maxk=f"{max(ys):.2f}",
                                    mink=f"{abs(min(ys)):.2f}", dist=f"{min(track['distance_km']):.0f}"))
        t = self.dop_table
        t.setRowCount(len(self.doppler_rows))
        for r, row in enumerate(self.doppler_rows):
            values = [fmt_time(row[0], seconds=True), f"{row[1]:.1f}", f"{row[2]:.1f}", f"{row[3]:.0f}",
                      f"{row[4]:.3f}", f"{row[5]:+.0f}", f"{row[6]:.6f}"]
            for c, v in enumerate(values):
                t.setItem(r, c, QTableWidgetItem(v))
        t.resizeColumnsToContents()

    def _export_doppler(self) -> None:
        if not self.doppler_rows or self.current_pass is None:
            QMessageBox.information(self, tr("app_title"), tr("select_pass_first"))
            return
        p = self.current_pass
        name = "".join(ch if ch.isalnum() else "_" for ch in p.name)
        default = os.path.join(documents_dir(), f"doppler_{name}_{local(p.rise):%Y%m%d_%H%M}.csv")
        path, _ = QFileDialog.getSaveFileName(self, tr("export_csv"), default, "CSV (*.csv)")
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["time_local", "elevation_deg", "azimuth_deg", "distance_km", "range_rate_km_s",
                        "doppler_hz", "receive_mhz", "satellite", "downlink_mhz"])
            for row in self.doppler_rows:
                w.writerow([local(row[0]).strftime("%Y-%m-%d %H:%M:%S"), f"{row[1]:.2f}", f"{row[2]:.2f}",
                            f"{row[3]:.1f}", f"{row[4]:.4f}", f"{row[5]:.1f}", f"{row[6]:.6f}",
                            p.name, f"{self.dop_freq.value():.3f}"])
        self.statusBar().showMessage(tr("export_done", path=path), 8000)

    # --------------------------------------------------------------- log
    def _load_log(self) -> list:
        try:
            with open(self.log_path, "r", newline="", encoding="utf-8-sig") as f:
                return list(csv.DictReader(f))
        except OSError:
            return []

    def _save_log(self) -> None:
        tmp = self.log_path + ".tmp"
        with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=LOG_FIELDS)
            w.writeheader()
            for row in self.log_rows:
                w.writerow({k: row.get(k, "") for k in LOG_FIELDS})
        os.replace(tmp, self.log_path)

    def _add_log(self) -> None:
        p = self.current_pass
        if p is None:
            QMessageBox.information(self, tr("app_title"), tr("select_pass_first"))
            return
        self.log_rows.append({
            "logged_at": datetime.now().astimezone().strftime("%Y-%m-%d %H:%M"),
            "station": self.settings["station_name"],
            "satellite": p.name,
            "norad": p.norad,
            "rise_local": local(p.rise).strftime("%Y-%m-%d %H:%M"),
            "max_elevation": f"{p.max_elevation:.0f}",
            "frequency_mhz": f"{self.dop_freq.value():.3f}",
            "result": self.result_combo.currentData(),
            "notes": self.notes_edit.text().strip(),
        })
        try:
            self._save_log()
        except OSError as e:
            QMessageBox.warning(self, tr("app_title"), str(e))
            return
        self.notes_edit.clear()
        self._fill_log_table()
        self.statusBar().showMessage(tr("log_added"), 5000)

    def _fill_log_table(self) -> None:
        t = self.log_table
        t.setRowCount(len(self.log_rows))
        for r, row in enumerate(reversed(self.log_rows)):
            result = row.get("result", "")
            values = [row.get("logged_at", ""), row.get("satellite", ""), row.get("rise_local", ""),
                      f"{row.get('max_elevation', '')}°", row.get("frequency_mhz", ""),
                      tr(f"result_{result}") if result in RESULTS else result, row.get("notes", "")]
            for c, v in enumerate(values):
                item = QTableWidgetItem(v)
                if c == 5 and result == "good":
                    item.setForeground(GREEN)
                elif c == 5 and result == "none":
                    item.setForeground(RED)
                t.setItem(r, c, item)
        t.resizeColumnsToContents()

    def _delete_log(self) -> None:
        rows = self.log_table.selectionModel().selectedRows()
        if not rows:
            return
        index = len(self.log_rows) - 1 - rows[0].row()  # table shows newest first
        if 0 <= index < len(self.log_rows):
            del self.log_rows[index]
            self._save_log()
            self._fill_log_table()

    @staticmethod
    def _open_folder(path: str) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    # ---------------------------------------------------------- settings
    def _load_settings_into_form(self) -> None:
        s = self.settings
        self._setting_preset = True
        self.st_name.setText(s["station_name"])
        self.st_lat.setValue(float(s["lat"]))
        self.st_lon.setValue(float(s["lon"]))
        self.st_alt.setValue(int(s["alt_m"]))
        idx = self.st_preset.findData(s.get("preset", "custom"))
        if idx >= 0:
            self.st_preset.blockSignals(True)
            self.st_preset.setCurrentIndex(idx)
            self.st_preset.blockSignals(False)
        self._setting_preset = False
        self.st_minel.setValue(int(s["min_elevation"]))
        self.st_days.setValue(int(s["days_ahead"]))
        self.st_alerts.setChecked(bool(s["alerts_enabled"]))
        self.st_first.setValue(int(s["alert_first_min"]))
        self.st_second.setValue(int(s["alert_second_min"]))
        self.st_sound.setChecked(bool(s["alert_sound"]))
        self.st_tips.setChecked(bool(s.get("show_tips", True)))

    def _on_preset(self, _index: int) -> None:
        key = self.st_preset.currentData()
        if key in PRESETS:
            lat, lon, alt = PRESETS[key]
            self._setting_preset = True
            self.st_lat.setValue(lat)
            self.st_lon.setValue(lon)
            self.st_alt.setValue(alt)
            self._setting_preset = False

    def _on_coords_edited(self, *_args) -> None:
        if self._setting_preset:
            return
        idx = self.st_preset.findData("custom")
        self.st_preset.blockSignals(True)
        self.st_preset.setCurrentIndex(idx)
        self.st_preset.blockSignals(False)

    def _save_settings(self) -> None:
        s = self.settings
        s["station_name"] = self.st_name.text().strip() or "UpagrahaPath Ground Station"
        s["preset"] = self.st_preset.currentData() or "custom"
        s["lat"] = round(self.st_lat.value(), 4)
        s["lon"] = round(self.st_lon.value(), 4)
        s["alt_m"] = self.st_alt.value()
        s["min_elevation"] = self.st_minel.value()
        s["days_ahead"] = self.st_days.value()
        s["alerts_enabled"] = self.st_alerts.isChecked()
        s["alert_first_min"] = self.st_first.value()
        s["alert_second_min"] = self.st_second.value()
        s["alert_sound"] = self.st_sound.isChecked()
        s["show_tips"] = self.st_tips.isChecked()
        s.save()
        self._station = None
        self._apply_tips()
        self.recompute_passes()
        self._refresh_views(force=True)
        self.statusBar().showMessage(tr("saved"), 5000)

    # ------------------------------------------------------- orbit data
    def _update_tle_label(self) -> None:
        present = [int(n) for n in self.settings["tracked"] if int(n) in self.store.sats]
        age = self.store.oldest_age_days(present or list(self.store.sats))
        if age is None:
            self.tle_lbl.setText(tr("tle_none"))
            self.tle_lbl.setStyleSheet(f"color: {RED.name()};")
            self.tle_lbl.setToolTip("")
            return
        self.tle_lbl.setText(tr("tle_age", days=f"{age:.0f}"))
        if age > 14:
            self.tle_lbl.setStyleSheet(f"color: {RED.name()}; font-weight: bold;")
            self.tle_lbl.setToolTip(tr("tle_old_warning", days=f"{age:.0f}"))
        else:
            self.tle_lbl.setStyleSheet("")
            self.tle_lbl.setToolTip("")

    def _maybe_auto_update(self) -> None:
        if seconds_since(self.settings["last_tle_download"]) > AUTO_UPDATE_AFTER_S:
            self.update_tle(manual=False)

    def update_tle(self, manual: bool = True) -> None:
        if self._downloading:
            return
        recently = seconds_since(self.settings["last_tle_download"]) < MIN_DOWNLOAD_INTERVAL_S
        if recently and self.store.sats:
            self.statusBar().showMessage(tr("update_recent"), 8000)
            if not manual:
                self.tle_updated.emit(True)
            return
        self._downloading = True
        self.update_btn.setEnabled(False)
        self.statusBar().showMessage(tr("updating"))
        threading.Thread(target=lambda: self.bridge.tle_done.emit(download_groups()), daemon=True).start()

    def _on_tle_done(self, results) -> None:
        self._downloading = False
        self.update_btn.setEnabled(True)
        if not results:
            self.statusBar().showMessage(tr("update_fail"), 10000)
            self.tle_updated.emit(False)
            return
        try:
            count = self.store.save_downloaded(results)
        except OSError:
            self.statusBar().showMessage(tr("update_fail"), 10000)
            self.tle_updated.emit(False)
            return
        self.settings["last_tle_download"] = time.time()
        self.settings.save()
        self.fast_lists = None
        self.populate_satellites()
        self.recompute_passes()
        self._show_sat_info()
        self.statusBar().showMessage(tr("update_ok", count=count), 10000)
        self.tle_updated.emit(True)

    # ----------------------------------------------------- live + alerts
    def _tick(self) -> None:
        now = datetime.now(timezone.utc)
        if now.second == 0:  # once a minute: drop finished passes, refresh "now overhead" highlight
            self.fill_pass_table()

        current = next((p for p in self.passes if p.in_progress(now)), None)
        if current is not None:
            look = self.pred.look(current.norad, self.station(), now)
            el = look.elevation if look else 0.0
            text = tr("now_overhead", sat=current.name, el=f"{el:.0f}",
                      time=fmt_countdown((current.set - now).total_seconds()))
        else:
            nxt = next((p for p in self.passes if p.rise > now), None)
            if nxt is not None:
                text = tr("next_pass_in", sat=nxt.name, time=fmt_countdown((nxt.rise - now).total_seconds()),
                          when=f"{fmt_date(nxt.rise)} {fmt_time(nxt.rise)}")
            else:
                text = tr("no_next_pass")
        self.next_lbl.setText(text)
        if self.tray is not None:
            self.tray.setToolTip(f"{tr('app_title')}\n{text}")

        self._update_next_card(now)
        self._update_live(now)
        self.receive_tab.tick(now)
        if self.settings["alerts_enabled"]:
            self._check_alerts(now)

    def _update_live(self, now: datetime) -> None:
        n = self.current_norad
        look = self.pred.look(n, self.station(), now) if n is not None else None
        if look is None:
            for lbl in (self.lv_status, self.lv_az, self.lv_el, self.lv_dist, self.lv_rr):
                lbl.setText("-")
            self.sky.set_live(None, None)
            return
        above = look.elevation > 0
        self.lv_status.setText(tr("above_horizon") if above else tr("below_horizon"))
        self.lv_status.setStyleSheet(f"color: {GREEN.name()}; font-weight: bold;" if above else "")
        self.lv_az.setText(f"{look.azimuth:.1f}°  ({tr(compass_key(look.azimuth))})")
        self.lv_el.setText(f"{look.elevation:.1f}°")
        self.lv_dist.setText(f"{look.distance_km:,.0f} km")
        direction = tr("approaching") if look.range_rate_km_s < 0 else tr("receding")
        self.lv_rr.setText(f"{abs(look.range_rate_km_s):.2f} km/s  ({direction})")
        self.sky.set_live(look.elevation, look.azimuth)

    def _check_alerts(self, now: datetime) -> None:
        s = self.settings
        leads = sorted({int(s["alert_first_min"]), int(s["alert_second_min"])} - {0}, reverse=True)
        horizon = (leads[0] if leads else 0) * 60 + 120
        for p in self.passes:
            secs = (p.rise - now).total_seconds()
            if secs > horizon:
                break
            for lead in leads:
                key = (p.key, lead)
                if key not in self.fired and lead * 60 - 90 <= secs <= lead * 60 + 1:
                    self.fired.add(key)
                    self.notify(tr("alert_title"), tr(
                        "alert_body", sat=p.name, min=max(1, round(secs / 60)), time=fmt_time(p.rise),
                        el=f"{p.max_elevation:.0f}", dir=direction_text(p)), p=p)
            key = (p.key, "now")
            if key not in self.fired and -60 <= secs <= 0:
                self.fired.add(key)
                self.notify(tr("alert_now_title"), tr(
                    "alert_now_body", sat=p.name, el=f"{p.max_elevation:.0f}", time=fmt_time(p.culmination)), p=p)

    def notify(self, title: str, body: str, sound: bool = True, p=None, action=None) -> None:
        self._notify_action = action
        if p is not None:
            self._last_alert_pass = p
        if sound and self.settings["alert_sound"]:
            QApplication.beep()
        if self.tray is not None:
            self.tray.showMessage(title, body, self.icon, 20000)
        else:
            self.statusBar().showMessage(f"{title} — {body}", 20000)

    # ------------------------------------------------------ window/tray
    def _on_tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self._show_window()

    def _on_message_clicked(self) -> None:
        self._show_window()
        if self._notify_action is not None:
            action, self._notify_action = self._notify_action, None
            action()
            return
        if self._last_alert_pass is not None:
            self.select_pass(self._last_alert_pass)
            self.open_pass_guide(self._last_alert_pass)

    def _show_window(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _confirm_stop_recording(self) -> bool:
        if not self.receive_tab.rec.busy:
            return True
        ans = QMessageBox.question(self, tr("app_title"), tr("rx_quit_confirm"))
        if ans != QMessageBox.StandardButton.Yes:
            return False
        self.receive_tab.stop()
        return True

    def _quit(self) -> None:
        if not self._confirm_stop_recording():
            return
        self._really_quit = True
        if self.tray is not None:
            self.tray.hide()
        self.close()

    def closeEvent(self, event) -> None:
        wants_tray = (self.settings["alerts_enabled"] or self.settings.get("auto_record")
                      or self.receive_tab.rec.busy)
        keep_running = self.tray is not None and wants_tray and not self._really_quit
        if not keep_running:
            if not self._really_quit and not self._confirm_stop_recording():
                event.ignore()
                return
            event.accept()
            self.app.quit()
            return
        event.ignore()
        self.hide()
        if not self.settings.get("tray_hint_shown"):
            self.notify(tr("app_title"), tr("tray_running"), sound=False)
            self.settings["tray_hint_shown"] = True
            self.settings.save()
