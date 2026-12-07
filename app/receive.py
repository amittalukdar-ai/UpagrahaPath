"""Receive tab: UpagrahaPath runs SatDump for each Meteor pass.

The person never needs SatDump's own menus: UpagrahaPath finds SatDump, checks the
setup, starts SatDump a minute before the satellite rises, shows the live
signal strength, and hands the pictures to the Pictures tab.
"""

import os
import threading
import time
from datetime import datetime, timedelta, timezone

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QFormLayout, QGroupBox,
                               QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPlainTextEdit, QProgressBar,
                               QPushButton, QScrollArea, QSlider, QSpinBox, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from . import satdump as sd
from .fmt import fmt_countdown, fmt_date, fmt_time, local
from .i18n import tr
from .learn import InfoButton, LearnChips, label_with_info
from .predict import compass_key
from .satellites import METEOR_NORADS
from .widgets import GREEN, RED

MANUAL_CHECKS = [("chk_dongle", "sdr"), ("chk_driver", "driver"), ("chk_antenna", "antenna"),
                 ("chk_alone", None), ("chk_power", None)]
COLS = ["col_satellite", "col_date", "col_rise", "col_max_el", "col_duration", "rx_col_plan"]


class _Bridge(QObject):
    probed = Signal(object)


def _wrap(text_key: str = "") -> QLabel:
    lbl = QLabel()
    lbl.setWordWrap(True)
    lbl.setTextFormat(Qt.TextFormat.RichText)
    lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
    lbl.setOpenExternalLinks(True)
    return lbl


class ReceiveTab(QWidget):
    def __init__(self, main) -> None:
        super().__init__()
        self.main = main
        self.settings = main.settings
        self.info = sd.SatDumpInfo(error="sd_err_notfound")
        self.probing = False
        self.passes = []
        self.armed: set[str] = set()
        self.started: set[str] = set()
        self.results: dict[str, int] = {}
        self.warned: set[str] = set()
        self.state = "idle"
        self.current = None
        self.last = None
        self.stats = {"snr": None, "peak": None, "locked": None}

        self.bridge = _Bridge()
        self.bridge.probed.connect(self._on_probed)
        self.rec = sd.Recorder()
        self.rec.line.connect(self._on_line)
        self.rec.stats.connect(self._on_stats)
        self.rec.phase.connect(self._on_phase)
        self.rec.done.connect(self._on_done)
        self._build()

    # ------------------------------------------------------------- layout
    def _build(self) -> None:
        m = self.main
        outer = QVBoxLayout(self)
        outer.addWidget(m._tip("tip_receive"))
        cols = QHBoxLayout()
        outer.addLayout(cols, 1)

        # ---- left: SatDump, checklist, radio settings
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)

        box = QGroupBox()
        m.bind(box.setTitle, "rx_satdump_box")
        bv = QVBoxLayout(box)
        self.sd_status = _wrap()
        bv.addWidget(self.sd_status)
        row = QHBoxLayout()
        self.find_btn = m._button("rx_find", self.find_satdump)
        row.addWidget(self.find_btn)
        row.addWidget(m._button("rx_browse", self.browse_satdump))
        row.addStretch(1)
        bv.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(m._button("rx_download", lambda: QDesktopServices.openUrl(QUrl(sd.SATDUMP_DOWNLOAD))))
        row.addWidget(InfoButton("satdump"))
        row.addStretch(1)
        bv.addLayout(row)
        lv.addWidget(box)

        box = QGroupBox()
        m.bind(box.setTitle, "rx_ready_box")
        bv = QVBoxLayout(box)
        self.auto_check = _wrap()
        bv.addWidget(self.auto_check)
        self.checks = {}
        saved = set(self.settings.get("rx_checks", []))
        for key, cid in MANUAL_CHECKS:
            cb = QCheckBox()
            m.bind(cb.setText, key)
            cb.setChecked(key in saved)
            cb.toggled.connect(self._save_checks)
            self.checks[key] = cb
            h = QHBoxLayout()
            h.addWidget(cb)
            if cid:
                h.addWidget(InfoButton(cid))
            if key == "chk_driver":
                h.addWidget(m._button("rx_zadig", lambda: QDesktopServices.openUrl(QUrl(sd.ZADIG_URL))))
            h.addStretch(1)
            bv.addLayout(h)
        self.test_lbl = _wrap()
        bv.addWidget(self.test_lbl)
        self.test_btn = m._button("rx_test", self.run_test)
        bv.addWidget(self.test_btn, 0, Qt.AlignmentFlag.AlignLeft)
        lv.addWidget(box)

        box = QGroupBox()
        m.bind(box.setTitle, "rx_settings_box")
        form = QFormLayout(box)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.freq = QComboBox()
        self.pipe = QComboBox()
        self.gain = QSlider(Qt.Orientation.Horizontal)
        self.gain.setRange(0, int(sd.GAIN_MAX * 10))
        self.gain_val = QLabel()
        self.gain_val.setMinimumWidth(60)
        gain_row = QWidget()
        gh = QHBoxLayout(gain_row)
        gh.setContentsMargins(0, 0, 0, 0)
        gh.addWidget(self.gain, 1)
        gh.addWidget(self.gain_val)
        self.rate = QComboBox()
        self.bias = QCheckBox()
        m.bind(self.bias.setText, "rx_bias_text")
        for key, widget, cid in (("rx_freq", self.freq, "frequency"), ("rx_pipeline", self.pipe, "pipeline"),
                                 ("rx_gain", gain_row, "gain"), ("rx_rate", self.rate, "sample_rate"),
                                 ("rx_bias", self.bias, "bias_tee")):
            form.addRow(label_with_info(m._label(key), cid), widget)
        form.addRow(m._button("rx_reset", self.reset_settings))
        form.addRow(m._label("rx_settings_hint", wrap=True))
        lv.addWidget(box)
        lv.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(left)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(390)
        scroll.setMaximumWidth(540)
        cols.addWidget(scroll)

        # ---- right: passes, live status, technical log
        right = QVBoxLayout()
        box = QGroupBox()
        m.bind(box.setTitle, "rx_passes_box")
        bv = QVBoxLayout(box)
        self.table = QTableWidget(0, len(COLS))
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.itemSelectionChanged.connect(self._update_arm_button)
        self.table.setMinimumHeight(150)
        bv.addWidget(self.table, 1)
        row = QHBoxLayout()
        self.arm_btn = QPushButton()
        self.arm_btn.clicked.connect(self.toggle_arm)
        row.addWidget(self.arm_btn)
        row.addStretch(1)
        bv.addLayout(row)
        row = QHBoxLayout()
        self.auto = QCheckBox()
        m.bind(self.auto.setText, "rx_auto")
        self.auto.setChecked(bool(self.settings.get("auto_record")))
        self.auto.toggled.connect(self._auto_changed)
        self.auto_min = QSpinBox()
        self.auto_min.setRange(10, 80)
        self.auto_min.setSuffix("°")
        self.auto_min.setValue(int(self.settings.get("auto_min_el", 30)))
        self.auto_min.valueChanged.connect(self._auto_changed)
        row.addWidget(self.auto)
        row.addWidget(self.auto_min)
        row.addWidget(InfoButton("max_elevation"))
        row.addStretch(1)
        bv.addLayout(row)
        self.awake_lbl = m._label("rx_awake_note", wrap=True)
        bv.addWidget(self.awake_lbl)
        right.addWidget(box, 3)

        box = QGroupBox()
        m.bind(box.setTitle, "rx_now_box")
        bv = QVBoxLayout(box)
        self.phase_lbl = QLabel()
        self.phase_lbl.setWordWrap(True)
        self.detail_lbl = _wrap()
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setTextVisible(False)
        self.progress.setMaximumHeight(14)
        bv.addWidget(self.phase_lbl)
        bv.addWidget(self.detail_lbl)
        bv.addWidget(self.progress)
        srow = QHBoxLayout()
        self.snr_name = m._label("rx_snr_name")
        srow.addWidget(label_with_info(self.snr_name, "snr"))
        self.snr_bar = QProgressBar()
        self.snr_bar.setRange(0, 120)
        self.snr_bar.setTextVisible(False)
        self.snr_bar.setMaximumHeight(14)
        srow.addWidget(self.snr_bar, 1)
        self.snr_val = QLabel("—")
        self.snr_val.setMinimumWidth(70)
        srow.addWidget(self.snr_val)
        bv.addLayout(srow)
        self.lock_lbl = QLabel()
        self.sat_lbl = QLabel()
        bv.addWidget(self.lock_lbl)
        bv.addWidget(self.sat_lbl)
        row = QHBoxLayout()
        self.stop_btn = m._button("rx_stop", self.stop)
        self.folder_btn = m._button("rx_open_folder", self._open_current_folder)
        self.pics_btn = m._button("rx_see_pictures", lambda: m.go_tab("pictures"))
        for b in (self.stop_btn, self.folder_btn, self.pics_btn):
            row.addWidget(b)
        row.addStretch(1)
        bv.addLayout(row)
        right.addWidget(box, 2)

        self.log_box = QGroupBox()
        self.log_box.setCheckable(True)
        self.log_box.setChecked(False)
        m.bind(self.log_box.setTitle, "rx_log_box")
        lb = QVBoxLayout(self.log_box)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(3000)
        f = QFont("Consolas")
        f.setStyleHint(QFont.StyleHint.Monospace)
        self.log_view.setFont(f)
        self.log_view.setVisible(False)
        self.log_box.toggled.connect(self.log_view.setVisible)
        lb.addWidget(self.log_view)
        right.addWidget(self.log_box, 1)
        right.addWidget(LearnChips(["satdump", "lrpt", "snr", "gain"]))
        cols.addLayout(right, 1)

        for w in (self.freq, self.pipe, self.rate):
            w.currentIndexChanged.connect(self._settings_changed)
        self.gain.valueChanged.connect(self._settings_changed)
        self.bias.toggled.connect(self._bias_toggled)

    # ------------------------------------------------------- translations
    def retranslate(self) -> None:
        s = self.settings
        self._fill(self.freq, [(tr("rx_freq_main"), 137.9), (tr("rx_freq_backup"), 137.1)], float(s["sd_freq"]))
        self._fill(self.pipe, [(tr("rx_pipe_72"), "72k"), (tr("rx_pipe_80"), "80k")], s["sd_pipeline"])
        self._fill(self.rate, [(tr("rx_rate_1024"), 1024000), (tr("rx_rate_2048"), 2048000),
                               (tr("rx_rate_2400"), 2400000)], int(s["sd_samplerate"]))
        self.gain.blockSignals(True)
        self.gain.setValue(int(round(float(s["sd_gain"]) * 10)))
        self.gain.blockSignals(False)
        self.bias.blockSignals(True)
        self.bias.setChecked(bool(s["sd_bias"]))
        self.bias.blockSignals(False)
        self.gain_val.setText(f"{float(s['sd_gain']):.1f} dB")
        self.table.setHorizontalHeaderLabels([tr(k) for k in COLS])
        bold = QFont(self.font())
        bold.setBold(True)
        bold.setPointSizeF(bold.pointSizeF() + 2)
        self.phase_lbl.setFont(bold)
        self._show_satdump()
        self._show_test()
        self.fill_table()
        self._update_arm_button()
        self._update_now(datetime.now(timezone.utc))

    @staticmethod
    def _fill(combo: QComboBox, items, select) -> None:
        combo.blockSignals(True)
        combo.clear()
        for text, data in items:
            combo.addItem(text, data)
        idx = combo.findData(select)
        combo.setCurrentIndex(idx if idx >= 0 else 0)
        combo.blockSignals(False)

    # ------------------------------------------------------------ SatDump
    def start_probe(self, path: str | None = None) -> None:
        if self.probing:
            return
        self.probing = True
        self._show_satdump()
        saved = path if path is not None else self.settings.get("satdump_path", "")

        def work():
            info = sd.probe(saved) if path else sd.find_and_probe(saved)
            self.bridge.probed.emit(info)

        threading.Thread(target=work, daemon=True).start()

    def find_satdump(self) -> None:
        self.start_probe()

    def browse_satdump(self) -> None:
        start = os.path.dirname(self.settings.get("satdump_path", "")) or os.path.expanduser("~")
        flt = "satdump.exe (satdump.exe);;*.exe (*.exe)" if sd.IS_WIN else "satdump (satdump*);;* (*)"
        path, _ = QFileDialog.getOpenFileName(self, tr("rx_browse"), start, flt)
        if path:
            self.start_probe(path)

    def _on_probed(self, info) -> None:
        self.probing = False
        self.info = info
        if info.ok:
            self.settings["satdump_path"] = info.path
            self.settings.save()
        self._show_satdump()
        self._update_now(datetime.now(timezone.utc))

    def _show_satdump(self) -> None:
        if self.probing:
            self.sd_status.setText(tr("rx_sd_looking"))
            self.find_btn.setEnabled(False)
            self.auto_check.setText("⏳ " + tr("rx_sd_looking"))
            return
        self.find_btn.setEnabled(True)
        if self.info.ok:
            extra = f" <i>({tr('rx_sd_legacy')})</i>" if self.info.legacy else ""
            self.sd_status.setText(tr("rx_sd_found", version=self.info.version, path=self.info.path) + extra)
            self.auto_check.setText(f"<span style='color:#2EA043'>✓</span> {tr('chk_satdump_ok', version=self.info.version)}")
        else:
            why = tr(self.info.error or "sd_err_notfound")
            detail = f"<br><small>{self.info.detail}</small>" if self.info.detail else ""
            self.sd_status.setText(f"<span style='color:#CF222E'>✗</span> {why}{detail}")
            self.auto_check.setText(f"<span style='color:#CF222E'>✗</span> {tr('chk_satdump_no')}")

    def _show_test(self) -> None:
        when = self.settings.get("sd_test_ok")
        if when:
            self.test_lbl.setText(f"<span style='color:#2EA043'>✓</span> {tr('rx_test_passed', when=when)}")
        else:
            self.test_lbl.setText(tr("rx_test_not_yet"))

    def _save_checks(self, *_a) -> None:
        self.settings["rx_checks"] = [k for k, cb in self.checks.items() if cb.isChecked()]
        self.settings.save()

    # ----------------------------------------------------------- settings
    def _settings_changed(self, *_a) -> None:
        s = self.settings
        s["sd_freq"] = float(self.freq.currentData() or 137.9)
        s["sd_pipeline"] = self.pipe.currentData() or "72k"
        s["sd_samplerate"] = int(self.rate.currentData() or 1024000)
        s["sd_gain"] = round(self.gain.value() / 10, 1)
        self.gain_val.setText(f"{s['sd_gain']:.1f} dB")
        s.save()

    def _bias_toggled(self, on: bool) -> None:
        if on:
            ans = QMessageBox.question(self, tr("rx_bias"), tr("rx_bias_warn"))
            if ans != QMessageBox.StandardButton.Yes:
                self.bias.blockSignals(True)
                self.bias.setChecked(False)
                self.bias.blockSignals(False)
                on = False
        self.settings["sd_bias"] = bool(on)
        self.settings.save()

    def reset_settings(self) -> None:
        self.settings.update(sd.RECOMMENDED)
        self.settings.save()
        self.retranslate()

    def _auto_changed(self, *_a) -> None:
        self.settings["auto_record"] = self.auto.isChecked()
        self.settings["auto_min_el"] = self.auto_min.value()
        self.settings.save()
        sd.keep_awake(self.settings["auto_record"] or self.rec.busy)
        self.fill_table()
        self._update_now(datetime.now(timezone.utc))

    # ------------------------------------------------------------- passes
    def refresh_passes(self) -> None:
        store = self.main.store
        norads = [n for n in METEOR_NORADS if n in store.sats]
        now = datetime.now(timezone.utc)
        try:
            self.passes = self.main.pred.passes(norads, self.main.station(), now - timedelta(minutes=20), 2.0, 10.0)
        except Exception:
            self.passes = []
        self.passes = [p for p in self.passes if p.set > now]
        self.fill_table()

    def _wanted(self, p) -> bool:
        if p.key in self.armed:
            return True
        return bool(self.settings.get("auto_record")) and p.max_elevation >= float(self.settings.get("auto_min_el", 30))

    def _plan_text(self, p) -> tuple[str, object]:
        if self.current and self.current.get("pass") is not None and self.current["pass"].key == p.key \
                and self.rec.busy:
            return tr("rx_plan_recording"), RED
        if p.key in self.results:
            n = self.results[p.key]
            return (tr("rx_plan_done", n=n), GREEN) if n else (tr("rx_plan_none"), RED)
        if p.key in self.armed:
            return tr("rx_plan_chosen"), GREEN
        if self.settings.get("auto_record"):
            if p.max_elevation >= float(self.settings.get("auto_min_el", 30)):
                return tr("rx_plan_auto"), GREEN
            return tr("rx_plan_low"), None
        return "", None

    def fill_table(self) -> None:
        now = datetime.now(timezone.utc)
        shown = [p for p in self.passes if p.set > now]
        sel = self._selected()
        self.table.setRowCount(len(shown))
        for r, p in enumerate(shown):
            plan, color = self._plan_text(p)
            vals = [p.name, fmt_date(p.rise), fmt_time(p.rise), f"{p.max_elevation:.0f}°",
                    tr("minutes_short", m=f"{p.duration_min:.0f}"), plan]
            for c, v in enumerate(vals):
                item = QTableWidgetItem(v)
                if c == len(vals) - 1 and color is not None:
                    item.setForeground(color)
                self.table.setItem(r, c, item)
        self._shown = shown
        if sel is not None:
            for r, p in enumerate(shown):
                if p.key == sel.key:
                    self.table.selectRow(r)
        self.table.resizeColumnsToContents()

    def _selected(self):
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        shown = getattr(self, "_shown", [])
        if rows and rows[0].row() < len(shown):
            return shown[rows[0].row()]
        return None

    def _update_arm_button(self) -> None:
        p = self._selected()
        self.arm_btn.setEnabled(p is not None)
        self.arm_btn.setText(tr("rx_disarm") if (p is not None and p.key in self.armed) else tr("rx_arm"))

    def toggle_arm(self) -> None:
        p = self._selected()
        if p is None:
            return
        if p.key in self.armed:
            self.armed.discard(p.key)
        else:
            self.armed.add(p.key)
            if not self.info.ok:
                QMessageBox.information(self, tr("app_title"), tr("rx_arm_no_satdump"))
        self.fill_table()
        self._update_arm_button()
        self._update_now(datetime.now(timezone.utc))

    # ------------------------------------------------------------ running
    def tick(self, now: datetime) -> None:
        self._update_now(now)
        if self.rec.busy or self.probing:
            return
        for p in self.passes:
            if p.key in self.started or p.set <= now or not self._wanted(p):
                continue
            if p.rise - timedelta(seconds=sd.START_EARLY_S) <= now < p.set - timedelta(seconds=sd.MIN_LEFT_S):
                if not self.info.ok:
                    if p.key not in self.warned:
                        self.warned.add(p.key)
                        self.main.notify(tr("app_title"), tr("rx_cannot_record", sat=p.name))
                    continue
                self.start_pass(p, now)
                break

    def _job(self, folder: str, timeout: int, finish: bool, test: bool, meta: dict) -> dict:
        s = self.settings
        port = sd.free_port()
        cmd = sd.live_command(self.info, folder, freq_mhz=float(s["sd_freq"]), pipeline_key=s["sd_pipeline"],
                              gain=float(s["sd_gain"]), samplerate=int(s["sd_samplerate"]), bias=bool(s["sd_bias"]),
                              timeout_s=timeout, http_port=port, finish=finish)
        info, key = self.info, s["sd_pipeline"]
        return {"cmd": cmd, "cwd": os.path.dirname(info.path) or None, "out_dir": folder, "timeout_s": timeout,
                "http_port": port, "meta": meta, "test": test,
                "offline": None if test else (lambda cadu: sd.offline_command(info, key, cadu, folder))}

    def _begin(self, job: dict, p, test: bool) -> None:
        self.current = {"pass": p, "folder": job["out_dir"], "t0": time.time(), "timeout": job["timeout_s"],
                        "test": test}
        self.stats = {"snr": None, "peak": None, "locked": None}
        self.snr_bar.setValue(0)
        self.snr_val.setText("—")
        self.state = "testing" if test else "recording"
        self.log_view.appendPlainText("")
        self.rec.start(job)
        sd.keep_awake(True)
        self.fill_table()
        self._update_now(datetime.now(timezone.utc))

    def start_pass(self, p, now: datetime) -> None:
        s = self.settings
        folder = os.path.join(sd.passes_dir(), f"{local(p.rise):%Y-%m-%d_%H%M}_{sd.safe_name(p.name)}")
        os.makedirs(folder, exist_ok=True)
        timeout = int((p.set - now).total_seconds()) + sd.STOP_LATE_S
        meta = {"norad": p.norad, "satellite": p.name, "rise": p.rise.isoformat(), "set": p.set.isoformat(),
                "max_elevation": round(p.max_elevation, 1), "frequency_mhz": s["sd_freq"],
                "pipeline": s["sd_pipeline"], "gain": s["sd_gain"], "samplerate": s["sd_samplerate"],
                "bias": s["sd_bias"], "station": s["station_name"], "lat": s["lat"], "lon": s["lon"],
                "started": datetime.now(timezone.utc).isoformat(), "satdump_version": self.info.version}
        sd.write_meta(folder, meta)
        self.started.add(p.key)
        self._begin(self._job(folder, timeout, True, False, meta), p, test=False)
        self.main.notify(tr("rx_started_title", sat=p.name),
                         tr("rx_started_body", time=fmt_countdown(timeout)), sound=False)

    def run_test(self) -> None:
        if self.rec.busy:
            return
        if not self.info.ok:
            QMessageBox.information(self, tr("rx_test"), tr("rx_test_need_satdump"))
            return
        nxt = next((p for p in self.passes if self._wanted(p) and p.key not in self.started), None)
        if nxt is not None and (nxt.rise - datetime.now(timezone.utc)).total_seconds() < 180:
            QMessageBox.information(self, tr("rx_test"), tr("rx_test_pass_soon"))
            return
        folder = os.path.join(sd.test_dir(), datetime.now().strftime("%Y-%m-%d_%H%M%S"))
        self._begin(self._job(folder, sd.TEST_SECONDS, False, True, {}), None, test=True)

    def stop(self) -> None:
        if self.rec.busy:
            self.rec.stop()

    def _on_line(self, text: str) -> None:
        self.log_view.appendPlainText(text)

    def _on_stats(self, st: dict) -> None:
        self.stats = st
        snr = st.get("snr")
        if snr is None:
            return
        self.snr_bar.setValue(max(0, min(120, int(snr * 10))))
        color = "#CF222E" if snr < 3 else "#f0b414" if snr < 5 else "#2EA043"
        self.snr_bar.setStyleSheet(f"QProgressBar::chunk {{ background: {color}; }}")
        self.snr_val.setText(f"{snr:.1f} dB")

    def _on_phase(self, phase: str) -> None:
        if phase == "processing" and self.state != "testing":
            self.state = "processing"
        self._update_now(datetime.now(timezone.utc))

    def _on_done(self, r: dict) -> None:
        self.last = r
        cur = self.current or {}
        self.current = None
        if r["test"]:
            if r["ok"]:
                self.settings["sd_test_ok"] = datetime.now().strftime("%Y-%m-%d %H:%M")
                self.settings.save()
                self.state = "test_ok"
                QMessageBox.information(self, tr("rx_test"), tr("rx_test_ok_msg"))
            else:
                self.state = "failed"
                QMessageBox.warning(self, tr("rx_test"), tr("rx_test_fail_msg", why=self._why(r)))
            self._show_test()
        else:
            p = cur.get("pass")
            n = len(r["images"])
            meta = dict(r.get("meta") or {})
            meta.update({"ended": datetime.now(timezone.utc).isoformat(), "images": n,
                         "peak_snr": r["peak_snr"], "locked": r["locked"], "stopped": r["stopped"],
                         "errors": r["errors"]})
            sd.write_meta(r["out_dir"], meta)
            if p is not None:
                self.results[p.key] = n
            self.state = "done" if n else "failed"
            result = "good" if n >= 5 else "partial" if n else "none"
            snr = f"{r['peak_snr']:.1f}" if r["peak_snr"] is not None else "—"
            if p is not None:
                self.main.add_auto_log(p, float(meta.get("frequency_mhz", 137.9)), result,
                                       tr("rx_log_note", n=n, snr=snr))
            if n:
                self.main.notify(tr("rx_done_title", n=n), tr("rx_done_body", sat=meta.get("satellite", "")),
                                 action=lambda: self.main.go_tab("pictures"))
            else:
                self.main.notify(tr("rx_none_title"), tr("rx_none_body"), action=lambda: self.main.go_tab("receive"))
            self.main.pictures_tab.refresh(select=r["out_dir"])
        sd.keep_awake(bool(self.settings.get("auto_record")))
        self.fill_table()
        self._update_now(datetime.now(timezone.utc))

    def _why(self, r: dict) -> str:
        if r.get("errors"):
            return tr(r["errors"][0])
        if r.get("stopped"):
            return tr("rx_stopped_note")
        return tr("rx_no_pictures_help")

    def _open_current_folder(self) -> None:
        folder = (self.current or {}).get("folder") or (self.last or {}).get("out_dir") or sd.passes_dir()
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    # ---------------------------------------------------------- live view
    def _update_now(self, now: datetime) -> None:
        busy = self.rec.busy
        self.stop_btn.setEnabled(busy)
        self.test_btn.setEnabled(not busy and self.info.ok)
        self.folder_btn.setEnabled(bool(self.current or self.last))
        self.pics_btn.setVisible(self.state == "done")
        cur = self.current
        if busy and cur:
            elapsed = time.time() - cur["t0"]
            total = max(1, cur["timeout"])
            self.progress.setValue(int(min(1.0, elapsed / total) * 1000))
            p = cur.get("pass")
            if self.state == "processing":
                self.phase_lbl.setText("⚙ " + tr("rx_phase_processing"))
                self.detail_lbl.setText(tr("rx_processing_detail"))
            elif cur["test"]:
                self.phase_lbl.setText("● " + tr("rx_phase_testing"))
                self.detail_lbl.setText(tr("rx_testing_detail", time=fmt_countdown(total - elapsed)))
            else:
                self.phase_lbl.setText("● " + tr("rx_phase_recording", sat=p.name if p else ""))
                self.detail_lbl.setText(tr("rx_recording_detail", time=fmt_countdown(total - elapsed)))
            locked = self.stats.get("locked")
            if locked is None:
                self.lock_lbl.setText(tr("rx_lock_unknown"))
            else:
                self.lock_lbl.setText(("✓ " + tr("rx_locked")) if locked else ("… " + tr("rx_searching")))
            if p is not None:
                look = self.main.pred.look(p.norad, self.main.station(), now)
                if look is not None:
                    self.sat_lbl.setText(tr("rx_sat_now", el=f"{look.elevation:.0f}", dir=tr(compass_key(look.azimuth))))
            else:
                self.sat_lbl.setText("")
            return

        self.progress.setValue(0)
        self.lock_lbl.setText("")
        self.sat_lbl.setText("")
        if self.state in ("done", "failed", "test_ok") and self.last is not None:
            r = self.last
            if self.state == "test_ok":
                self.phase_lbl.setText("✓ " + tr("rx_phase_test_ok"))
                self.detail_lbl.setText(tr("rx_test_ok_msg"))
            elif self.state == "done":
                self.phase_lbl.setText("✓ " + tr("rx_phase_done", n=len(r["images"])))
                self.detail_lbl.setText(tr("rx_done_detail"))
            else:
                self.phase_lbl.setText("✗ " + tr("rx_phase_failed"))
                self.detail_lbl.setText(self._why(r))
            nxt = self._next_planned(now)
            if nxt is not None:
                self.detail_lbl.setText(self.detail_lbl.text() + "<br><br>" + self._next_text(nxt, now))
            return
        if self.probing:
            self.phase_lbl.setText(tr("rx_phase_idle"))
            self.detail_lbl.setText(tr("rx_sd_looking"))
            return
        if not self.info.ok:
            self.phase_lbl.setText(tr("rx_phase_setup"))
            self.detail_lbl.setText(tr("rx_setup_detail"))
            return
        self.phase_lbl.setText(tr("rx_phase_idle"))
        nxt = self._next_planned(now)
        self.detail_lbl.setText(self._next_text(nxt, now) if nxt is not None else tr("rx_nothing_planned"))

    def _next_planned(self, now: datetime):
        return next((p for p in self.passes if p.set > now and p.key not in self.started and self._wanted(p)), None)

    def _next_text(self, p, now: datetime) -> str:
        return tr("rx_next_planned", sat=p.name, when=f"{fmt_date(p.rise)} {fmt_time(p.rise)}",
                  time=fmt_countdown((p.rise - now).total_seconds() - sd.START_EARLY_S), el=f"{p.max_elevation:.0f}")
