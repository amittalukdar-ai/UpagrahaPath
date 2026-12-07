"""Help for beginners.

- WelcomeWizard: a 5-step setup shown on first start (language, location,
  orbit data, alerts, then an offer to take the tour).
- TourOverlay: a guided tour - the window darkens and a pop-up explains one
  part of the app at a time, with Next / Back buttons.
- PassGuideDialog: "How do I receive this pass?" - step-by-step instructions
  for the selected pass and that type of satellite.
"""

import html
from datetime import datetime, timezone

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .config import PRESETS
from .fmt import direction_text, elev_desc_key, fmt_countdown, fmt_date, fmt_time
from .i18n import tr
from .predict import Predictor, compass_key, quality_key
from .resources import resource
from .widgets import ACCENT


def _bold(base: QFont, extra: float = 0.0) -> QFont:
    f = QFont(base)
    f.setBold(True)
    if extra:
        f.setPointSizeF(base.pointSizeF() + extra)
    return f


# ------------------------------------------------------------------ tour ---
class TourOverlay(QWidget):
    """Darkens the window except one part, and explains it in a pop-up bubble."""

    def __init__(self, main, steps) -> None:
        super().__init__(main)
        self.main = main
        self.steps = steps  # list of (widget getter or None, text key, action on enter or None)
        self.index = 0
        self.target = QRect()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self.bubble = QFrame(self)
        self.bubble.setObjectName("tourBubble")
        pal = main.palette()
        self.bubble.setStyleSheet(
            f"#tourBubble {{ background: {pal.color(pal.ColorRole.Window).name()};"
            f" border: 2px solid {ACCENT.name()}; border-radius: 10px; }}")
        lay = QVBoxLayout(self.bubble)
        lay.setContentsMargins(16, 14, 16, 12)
        self.title = QLabel()
        self.title.setWordWrap(True)
        self.body = QLabel()
        self.body.setWordWrap(True)
        lay.addWidget(self.title)
        lay.addWidget(self.body)
        row = QHBoxLayout()
        self.counter = QLabel()
        row.addWidget(self.counter)
        row.addStretch(1)
        self.close_btn = QPushButton()
        self.close_btn.clicked.connect(self.finish)
        self.back_btn = QPushButton()
        self.back_btn.clicked.connect(self.back)
        self.next_btn = QPushButton()
        self.next_btn.setDefault(True)
        self.next_btn.clicked.connect(self.next)
        for b in (self.close_btn, self.back_btn, self.next_btn):
            row.addWidget(b)
        lay.addLayout(row)
        self.bubble.setFixedWidth(420)
        main.installEventFilter(self)

    def start(self) -> None:
        self.setGeometry(self.main.rect())
        self.show()
        self.raise_()
        self.setFocus()
        self._show(0)

    def _show(self, i: int, run_action: bool = True) -> None:
        self.index = i
        getter, key, action = self.steps[i]
        if action is not None and run_action:
            action()
            QApplication.processEvents()
        widget = getter() if getter is not None else None
        if widget is not None and widget.isVisible():
            self.target = QRect(widget.mapTo(self.main, QPoint(0, 0)), widget.size())
        else:
            self.target = QRect()
        base = self.main.font()
        self.title.setFont(_bold(base, 2))
        self.title.setText(tr(f"{key}_title"))
        self.body.setText(tr(f"{key}_body"))
        self.counter.setText(tr("tour_step", n=i + 1, total=len(self.steps)))
        self.close_btn.setText(tr("tour_close"))
        self.back_btn.setText(tr("tour_back"))
        self.back_btn.setEnabled(i > 0)
        self.next_btn.setText(tr("tour_finish") if i == len(self.steps) - 1 else tr("tour_next"))
        self.bubble.adjustSize()
        self._place_bubble()
        self.update()
        self.setFocus()

    def _place_bubble(self) -> None:
        W, H, m = self.width(), self.height(), 12
        bw = self.bubble.width()
        bh = self.bubble.sizeHint().height()
        self.bubble.resize(bw, bh)
        t = self.target

        def clamp(x, y):
            return int(min(max(x, m), W - bw - m)), int(min(max(y, m), H - bh - m))

        if t.isNull():
            x, y = clamp((W - bw) / 2, (H - bh) / 2)
        else:
            halo = t.adjusted(-8, -8, 8, 8)
            for cx, cy in ((t.center().x() - bw / 2, t.bottom() + m),
                           (t.center().x() - bw / 2, t.top() - bh - m),
                           (t.right() + m, t.center().y() - bh / 2),
                           (t.left() - bw - m, t.center().y() - bh / 2)):
                x, y = clamp(cx, cy)
                if not QRect(x, y, bw, bh).intersects(halo):
                    break
            else:  # a whole page is highlighted: put the bubble inside it, near the bottom
                x, y = clamp(t.center().x() - bw / 2, t.bottom() - bh - 24)
        self.bubble.move(x, y)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        shade = QPainterPath()
        shade.addRect(QRectF(self.rect()))
        if not self.target.isNull():
            hole = QPainterPath()
            hole.addRoundedRect(QRectF(self.target.adjusted(-6, -6, 6, 6)), 8, 8)
            shade = shade.subtracted(hole)
            p.fillPath(shade, QColor(0, 0, 0, 150))
            p.setPen(QPen(ACCENT, 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(hole)
        else:
            p.fillPath(shade, QColor(0, 0, 0, 150))
        p.end()

    def eventFilter(self, obj, event) -> bool:
        if obj is self.main and event.type() == QEvent.Type.Resize:
            self.setGeometry(self.main.rect())
            QTimer.singleShot(0, lambda: self._show(self.index, run_action=False))
        return False

    def mousePressEvent(self, event) -> None:
        event.accept()  # clicks outside the bubble do nothing during the tour

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.finish()
        elif event.key() in (Qt.Key.Key_Right, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.next()
        elif event.key() == Qt.Key.Key_Left:
            self.back()

    def next(self) -> None:
        if self.index < len(self.steps) - 1:
            self._show(self.index + 1)
        else:
            self.finish()

    def back(self) -> None:
        if self.index > 0:
            self._show(self.index - 1)

    def finish(self) -> None:
        self.main.removeEventFilter(self)
        self.hide()
        self.main._tour = None
        self.deleteLater()


# ---------------------------------------------------------------- wizard ---
class WelcomeWizard(QDialog):
    PAGES = 5

    def __init__(self, main) -> None:
        super().__init__(main)
        self.main = main
        self.setModal(True)
        self.setMinimumSize(680, 500)
        self._binds = []
        self._start_tour = False

        outer = QVBoxLayout(self)
        self.step_lbl = QLabel()
        outer.addWidget(self.step_lbl)
        self.stack = QStackedWidget()
        outer.addWidget(self.stack, 1)
        for build in (self._page_language, self._page_location, self._page_orbit,
                      self._page_alerts, self._page_done):
            self.stack.addWidget(build())

        row = QHBoxLayout()
        self.skip_btn = self._button("wz_skip", lambda: self._finish(False))
        row.addWidget(self.skip_btn)
        row.addStretch(1)
        self.back_btn = self._button("wz_back", self._back)
        self.next_btn = QPushButton()
        self.next_btn.setDefault(True)
        self.next_btn.clicked.connect(self._next)
        row.addWidget(self.back_btn)
        row.addWidget(self.next_btn)
        outer.addLayout(row)

        main.tle_updated.connect(self._on_tle_updated)
        self.retranslate()
        self._go(0)

    # helpers
    def bind(self, setter, key):
        self._binds.append((setter, key))

    def _label(self, key, wrap=True):
        lbl = QLabel()
        lbl.setWordWrap(wrap)
        self.bind(lbl.setText, key)
        return lbl

    def _button(self, key, slot):
        b = QPushButton()
        self.bind(b.setText, key)
        b.clicked.connect(slot)
        return b

    def _page(self, title_key, body_key):
        w = QWidget()
        v = QVBoxLayout(w)
        title = self._label(title_key)
        title.setProperty("wzTitle", True)
        v.addWidget(title)
        v.addWidget(self._label(body_key))
        return w, v

    # pages
    def _page_language(self):
        w, v = self._page("wz_lang_title", "wz_lang_body")
        hello = QLabel("স্বাগতম!   ·   Welcome!   ·   स्वागत है!")
        hello.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hello.setProperty("wzHello", True)
        v.insertWidget(0, hello)
        logo = QLabel()
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setPixmap(QPixmap(resource("assets", "upagrahapath.png")).scaled(
            88, 88, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        v.insertWidget(0, logo)
        v.addSpacing(12)
        for code, name in (("as", "অসমীয়া"), ("en", "English"), ("hi", "हिन्दी")):
            b = QPushButton(name)
            b.setMinimumHeight(52)
            b.setProperty("wzBig", True)
            b.clicked.connect(lambda _c=False, code=code: self._choose_language(code))
            v.addWidget(b)
        v.addStretch(1)
        return w

    def _page_location(self):
        w, v = self._page("wz_loc_title", "wz_loc_body")
        s = self.main.settings
        self.loc_name = QLineEdit(s["station_name"])
        self.loc_preset = QComboBox()
        self.loc_lat = QDoubleSpinBox()
        self.loc_lat.setRange(-90, 90)
        self.loc_lat.setDecimals(4)
        self.loc_lat.setValue(float(s["lat"]))
        self.loc_lon = QDoubleSpinBox()
        self.loc_lon.setRange(-180, 180)
        self.loc_lon.setDecimals(4)
        self.loc_lon.setValue(float(s["lon"]))
        self.loc_alt = QSpinBox()
        self.loc_alt.setRange(-100, 9000)
        self.loc_alt.setValue(int(s["alt_m"]))
        self.loc_preset.currentIndexChanged.connect(self._on_preset)
        form = QFormLayout()
        for key, widget in (("station_name", self.loc_name), ("preset", self.loc_preset),
                            ("latitude", self.loc_lat), ("longitude", self.loc_lon), ("altitude", self.loc_alt)):
            form.addRow(self._label(key, wrap=False), widget)
        v.addLayout(form)
        v.addStretch(1)
        return w

    def _page_orbit(self):
        w, v = self._page("wz_tle_title", "wz_tle_body")
        btn = self._button("wz_download", self._download)
        btn.setMinimumHeight(40)
        v.addWidget(btn)
        self.orbit_status = QLabel()
        self.orbit_status.setWordWrap(True)
        v.addWidget(self.orbit_status)
        v.addStretch(1)
        return w

    def _page_alerts(self):
        w, v = self._page("wz_alert_title", "wz_alert_body")
        self.alert_box = QCheckBox()
        self.alert_box.setChecked(bool(self.main.settings["alerts_enabled"]))
        self.bind(self.alert_box.setText, "alerts_enabled")
        v.addWidget(self.alert_box)
        v.addWidget(self._button("test_alert", lambda: self.main.notify(tr("app_title"), tr("alert_test_body"))))
        v.addStretch(1)
        return w

    def _page_done(self):
        w, v = self._page("wz_done_title", "wz_next_pass")
        self.done_pass = QLabel()
        self.done_pass.setWordWrap(True)
        v.addWidget(self.done_pass)
        v.addSpacing(10)
        v.addWidget(self._label("wz_done_body"))
        tour = self._button("wz_start_tour", lambda: self._finish(True))
        tour.setMinimumHeight(44)
        tour.setProperty("wzBig", True)
        v.addWidget(tour)
        v.addStretch(1)
        return w

    # behaviour
    def retranslate(self):
        for setter, key in self._binds:
            setter(tr(key))
        self.setWindowTitle(tr("app_title"))
        base = QApplication.instance().font()
        for lbl in self.findChildren(QLabel):
            if lbl.property("wzTitle"):
                lbl.setFont(_bold(base, 4))
            elif lbl.property("wzHello"):
                lbl.setFont(_bold(base, 8))
        for b in self.findChildren(QPushButton):
            if b.property("wzBig"):
                b.setFont(_bold(base, 3))
        current = self.main.settings.get("preset", "custom")
        self.loc_preset.blockSignals(True)
        self.loc_preset.clear()
        for k in PRESETS:
            self.loc_preset.addItem(tr(f"city_{k}"), k)
        self.loc_preset.addItem(tr("custom"), "custom")
        self.loc_preset.setCurrentIndex(max(0, self.loc_preset.findData(current)))
        self.loc_preset.blockSignals(False)
        self._update_nav()

    def _on_preset(self, _i):
        key = self.loc_preset.currentData()
        if key in PRESETS:
            lat, lon, alt = PRESETS[key]
            self.loc_lat.setValue(lat)
            self.loc_lon.setValue(lon)
            self.loc_alt.setValue(alt)

    def _choose_language(self, code):
        self.main.set_language(code)
        self.retranslate()
        self._go(1)

    def _go(self, i):
        self.stack.setCurrentIndex(i)
        if i == self.PAGES - 1:
            p = self.main.next_good_pass(datetime.now(timezone.utc))
            if p is None:
                self.done_pass.setText(tr("np_none"))
            else:
                self.done_pass.setText(
                    f"<b>{html.escape(p.name)}</b><br>{fmt_date(p.rise)} {fmt_time(p.rise)} · "
                    f"{p.max_elevation:.0f}° · {html.escape(direction_text(p))}")
        if i == 2 and self.main._downloading:
            self.orbit_status.setText(tr("updating"))
        self._update_nav()

    def _update_nav(self):
        i = self.stack.currentIndex()
        self.step_lbl.setText(tr("wz_step", n=i + 1, total=self.PAGES))
        self.back_btn.setEnabled(i > 0)
        self.next_btn.setText(tr("wz_finish") if i == self.PAGES - 1 else tr("wz_next"))

    def _next(self):
        i = self.stack.currentIndex()
        if i == 1:
            self._save_location()
        if i == 3:
            self.main.settings["alerts_enabled"] = self.alert_box.isChecked()
            self.main.settings.save()
            self.main._load_settings_into_form()
        if i == self.PAGES - 1:
            self._finish(False)
        else:
            self._go(i + 1)

    def _back(self):
        self._go(max(0, self.stack.currentIndex() - 1))

    def _save_location(self):
        s = self.main.settings
        s["station_name"] = self.loc_name.text().strip() or "UpagrahaPath Ground Station"
        s["preset"] = self.loc_preset.currentData() or "custom"
        s["lat"] = round(self.loc_lat.value(), 4)
        s["lon"] = round(self.loc_lon.value(), 4)
        s["alt_m"] = self.loc_alt.value()
        s.save()
        self.main._load_settings_into_form()
        self.main._station = None
        self.main.recompute_passes()

    def _download(self):
        self.orbit_status.setText(tr("updating"))
        self.main.update_tle(manual=False)

    def _on_tle_updated(self, ok):
        self.orbit_status.setText(tr("update_ok", count=len(self.main.store.sats)) if ok else tr("update_fail"))

    def _finish(self, start_tour):
        self._start_tour = start_tour
        self.accept()

    def done(self, result):
        self.main.settings["first_run_done"] = True
        self.main.settings.save()
        try:
            self.main.tle_updated.disconnect(self._on_tle_updated)
        except (RuntimeError, TypeError):
            pass
        super().done(result)
        if self._start_tour:
            QTimer.singleShot(250, self.main.start_tour)


# ------------------------------------------------------------ pass guide ---
def satellite_kind(norad: int, name: str) -> str:
    if name.upper().startswith("METEOR"):
        return "meteor"
    if norad == 25544 or name.upper().startswith("ISS"):
        return "iss"
    return "generic"


def pass_guide_html(main, p) -> str:
    now = datetime.now(timezone.utc)
    esc = html.escape
    freq_mhz, freq_text = main.frequency_for(p.norad)
    rows = []
    if p.in_progress(now):
        when = tr("pg_now")
    else:
        when = tr("pg_when_value", date=fmt_date(p.rise), time=fmt_time(p.rise),
                  countdown=fmt_countdown((p.rise - now).total_seconds()))
    rows.append((tr("pg_when"), esc(when)))
    rows.append((tr("pg_where"), esc(tr("pg_where_value", rise=tr(compass_key(p.rise_azimuth)),
                                         time=fmt_time(p.culmination), el=f"{p.max_elevation:.0f}",
                                         set=tr(compass_key(p.set_azimuth))))))
    rows.append((tr("pg_length"), esc(tr("pg_length_value", dur=f"{p.duration_min:.0f}"))))
    rows.append((tr("pg_quality"), esc(f"{tr(quality_key(p.max_elevation))} - {tr(elev_desc_key(p.max_elevation))}")))
    freq_cell = esc(freq_text)
    if freq_mhz:
        track = main.pred.track(p.norad, main.station(), p, step_s=20)
        if track is not None:
            khz = abs(Predictor.doppler_hz(track["range_rate_km_s"], freq_mhz)).max() / 1000.0
            freq_cell += f"<br><small>{esc(tr('pg_doppler', khz=f'{khz:.1f}'))}</small>"
    rows.append((tr("frequencies"), freq_cell))

    kind = satellite_kind(p.norad, p.name)
    count = {"meteor": 6, "iss": 5, "generic": 5}[kind]
    values = {"time": fmt_time(p.rise), "set": fmt_time(p.set), "freq": f"{freq_mhz:.3f}" if freq_mhz else "?"}
    steps = "".join(f"<li style='margin-bottom:6px'>{esc(tr(f'pg_{kind}_{i}', **values))}</li>"
                    for i in range(1, count + 1))
    table = "".join(f"<tr><td style='padding:4px 12px 4px 0'><b>{esc(k)}</b></td><td style='padding:4px'>{v}</td></tr>"
                    for k, v in rows)
    return (f"<h2>{esc(p.name)}</h2><table>{table}</table>"
            f"<h3>{esc(tr('pg_steps'))}</h3><ol>{steps}</ol>"
            f"<p><b><font color='#2EA043'>{esc(tr('pg_after'))}</font></b></p>")


class PassGuideDialog(QDialog):
    def __init__(self, main, p) -> None:
        super().__init__(main)
        self.main, self.p = main, p
        self.setWindowTitle(tr("pg_title"))
        self.resize(700, 640)
        v = QVBoxLayout(self)
        browser = QTextBrowser()
        browser.setOpenExternalLinks(True)
        browser.setHtml(pass_guide_html(main, p))
        v.addWidget(browser, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        sky = QPushButton(tr("pg_open_sky"))
        sky.clicked.connect(self._open_sky)
        close = QPushButton(tr("close"))
        close.setDefault(True)
        close.clicked.connect(self.accept)
        row.addWidget(sky)
        row.addWidget(close)
        v.addLayout(row)

    def _open_sky(self):
        self.main.select_pass(self.p)
        self.main.tabs.setCurrentIndex(self.main.tab_index["sky"])
        self.accept()
