"""Hands-on experiments for the Learn tab.

Every explorer is a small simulation with sliders. The numbers are real
physics (orbital speed, wavelength, Doppler shift...), simplified only where
the drawing needs it. Texts come from translations/<lang>.json (keys ex_*).
"""

import math
import random
from datetime import datetime, timedelta, timezone

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import (QComboBox, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
                               QSlider, QVBoxLayout, QWidget)

from .i18n import tr
from .predict import compass_key
from .widgets import ACCENT, GREEN, RED, LineChart, SkyChart

R_E = 6371.0            # km, Earth radius
MU = 398600.4418        # km^3/s^2, Earth's gravity constant
C_KM_S = 299792.458     # speed of light
SIDEREAL_DAY = 86164.09
DIB_GUW_KM = 350        # Dibrugarh -> Guwahati, straight line
SKY_BLUE = QColor(47, 129, 247)


def period_s(h: float) -> float:
    return 2 * math.pi * math.sqrt((R_E + h) ** 3 / MU)


def speed_km_s(h: float) -> float:
    return math.sqrt(MU / (R_E + h))


def footprint_km(h: float) -> float:
    return 2 * R_E * math.acos(R_E / (R_E + h))


def slant_range_km(h: float, el_deg: float) -> float:
    e = math.radians(el_deg)
    return math.sqrt((R_E + h) ** 2 - (R_E * math.cos(e)) ** 2) - R_E * math.sin(e)


def num(x: float, digits: int = 0) -> str:
    return f"{x:,.{digits}f}"


def fmt_duration(sec: float) -> str:
    if sec < 120:
        return tr("ex_seconds", n=round(sec))
    if sec < 7200:
        return tr("ex_minutes", n=round(sec / 60))
    h = int(sec // 3600)
    return tr("ex_hm", h=h, m=round((sec - h * 3600) / 60))


def fmt_length(m: float) -> str:
    if m >= 10:
        return f"{m:.1f} m"
    if m >= 1:
        return f"{m:.2f} m"
    return f"{m * 100:.0f} cm"


class LogSlider(QSlider):
    """A slider that moves along a logarithmic scale (good for km and MHz)."""

    def __init__(self, lo: float, hi: float) -> None:
        super().__init__(Qt.Orientation.Horizontal)
        self.lo, self.hi = lo, hi
        self.setRange(0, 1000)

    def value_f(self) -> float:
        return self.lo * (self.hi / self.lo) ** (self.value() / 1000)

    def set_f(self, x: float) -> None:
        x = min(max(x, self.lo), self.hi)
        self.setValue(round(1000 * math.log(x / self.lo) / math.log(self.hi / self.lo)))


def readout() -> QLabel:
    lbl = QLabel()
    lbl.setWordWrap(True)
    lbl.setTextFormat(Qt.TextFormat.RichText)
    lbl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
    lbl.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
    return lbl


class Explorer(QWidget):
    def retranslate(self) -> None:
        pass


class AnimatedCanvas(QWidget):
    """Runs its timer only while visible, so hidden explorers cost nothing."""

    def __init__(self, interval_ms: int) -> None:
        super().__init__()
        self._timer = QTimer(self)
        self._timer.setInterval(interval_ms)
        self._timer.timeout.connect(self.step)

    def showEvent(self, e) -> None:
        self._timer.start()
        super().showEvent(e)

    def hideEvent(self, e) -> None:
        self._timer.stop()
        super().hideEvent(e)

    def step(self) -> None:
        self.update()


# ======================================================================= orbit
class OrbitCanvas(AnimatedCanvas):
    def __init__(self) -> None:
        super().__init__(33)
        self.h = 830.0
        self.angle = math.radians(60)
        self.you = ""
        self.setMinimumSize(300, 300)

    def step(self) -> None:
        # The ISS goes round in 6 seconds here; everything else at the same scale.
        speed_up = period_s(420) / 6.0
        self.angle += 2 * math.pi / (period_s(self.h) / speed_up) * 0.033
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        cx, cy = w / 2, h / 2
        p.fillRect(self.rect(), QColor(10, 16, 34))
        rnd = random.Random(7)
        p.setPen(QColor(200, 205, 230))
        for _ in range(70):
            p.drawPoint(QPointF(rnd.random() * w, rnd.random() * h))

        avail = min(w, h) / 2 - 16
        s = min(avail / (R_E + self.h), 0.40 * min(w, h) / R_E)
        re_px, ro_px = R_E * s, (R_E + self.h) * s
        grad = QRadialGradient(QPointF(cx - re_px * 0.35, cy - re_px * 0.35), re_px * 1.4)
        grad.setColorAt(0, QColor(90, 160, 245))
        grad.setColorAt(1, QColor(15, 55, 130))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(grad)
        p.drawEllipse(QPointF(cx, cy), re_px, re_px)

        a = self.angle
        lam = math.acos(R_E / (R_E + self.h))
        sx, sy = cx + ro_px * math.cos(a), cy - ro_px * math.sin(a)
        # what the satellite can see: a cone down to the yellow arc
        cone = QColor(ACCENT)
        cone.setAlpha(110)
        p.setPen(QPen(cone, 1))
        for edge in (a - lam, a + lam):
            p.drawLine(QPointF(sx, sy), QPointF(cx + re_px * math.cos(edge), cy - re_px * math.sin(edge)))
        pen = QPen(ACCENT, 5)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(QRectF(cx - re_px, cy - re_px, 2 * re_px, 2 * re_px),
                  int(math.degrees(a - lam) * 16), int(math.degrees(2 * lam) * 16))
        p.setPen(QPen(QColor(170, 180, 215), 1.2, Qt.PenStyle.DashLine))
        p.drawEllipse(QPointF(cx, cy), ro_px, ro_px)
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(1, 14):
            c = QColor(ACCENT)
            c.setAlpha(max(0, 160 - i * 12))
            p.setBrush(c)
            b = a - i * 0.05
            p.drawEllipse(QPointF(cx + ro_px * math.cos(b), cy - ro_px * math.sin(b)), 3, 3)
        p.setBrush(ACCENT)
        p.setPen(QPen(Qt.GlobalColor.white, 1))
        p.drawEllipse(QPointF(sx, sy), 6, 6)
        yx, yy = cx, cy - re_px
        p.setBrush(GREEN)
        p.drawEllipse(QPointF(yx, yy), 4, 4)
        p.setPen(Qt.GlobalColor.white)
        p.drawText(QPointF(yx + 8, yy - 6), self.you)
        p.end()


class OrbitExplorer(Explorer):
    PRESETS = [("ex_p_iss", 420), ("ex_p_meteor", 830), ("ex_p_gps", 20200), ("ex_p_tv", 35786)]

    def __init__(self) -> None:
        super().__init__()
        self.canvas = OrbitCanvas()
        self.slider = LogSlider(160, 36000)
        self.slider.valueChanged.connect(self._changed)
        self.slider_lbl = QLabel()
        self.buttons = []
        grid = QGridLayout()
        for i, (key, km) in enumerate(self.PRESETS):
            b = QPushButton()
            b.clicked.connect(lambda _c=False, km=km: self.slider.set_f(km))
            self.buttons.append((b, key, km))
            grid.addWidget(b, i // 2, i % 2)
        self.info = readout()
        right = QVBoxLayout()
        right.addWidget(self.slider_lbl)
        right.addWidget(self.slider)
        right.addLayout(grid)
        right.addWidget(self.info, 1)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.canvas, 1)
        lay.addLayout(right, 1)
        self.slider.set_f(830)

    def retranslate(self) -> None:
        self.slider_lbl.setText(tr("ex_alt_slider"))
        for b, key, km in self.buttons:
            b.setText(f"{tr(key)} · {num(km)} km")
        self.canvas.you = tr("ex_you")
        self._changed()

    def _changed(self, *_a) -> None:
        h = self.slider.value_f()
        self.canvas.h = h
        t = period_s(h)
        v = speed_km_s(h)
        lines = [tr("ex_alt", h=num(h)), tr("ex_period", t=fmt_duration(t)),
                 tr("ex_per_day", n=f"{86400 / t:.1f}"),
                 tr("ex_speed", v=f"{v:.2f}", kmh=num(v * 3600)),
                 tr("ex_dib_guw", t=fmt_duration(DIB_GUW_KM / v)),
                 tr("ex_sees", d=num(footprint_km(h)))]
        if abs(t - SIDEREAL_DAY) / SIDEREAL_DAY < 0.02:
            kind = tr("ex_geo")
        elif h < 2000:
            kind = tr("ex_leo")
        else:
            kind = tr("ex_meo")
        self.info.setText("<br>".join(lines) + f"<p>{kind}</p>")
        self.canvas.update()


# ========================================================================= sky
class SkyExplorer(Explorer):
    def __init__(self) -> None:
        super().__init__()
        self.chart = SkyChart()
        self.chart.setMinimumSize(280, 280)
        self.el = QSlider(Qt.Orientation.Horizontal)
        self.el.setRange(0, 90)
        self.az = QSlider(Qt.Orientation.Horizontal)
        self.az.setRange(0, 359)
        self.el_lbl, self.az_lbl = QLabel(), QLabel()
        for s in (self.el, self.az):
            s.valueChanged.connect(self._changed)
        self.info = readout()
        right = QVBoxLayout()
        for w in (self.el_lbl, self.el, self.az_lbl, self.az, self.info):
            right.addWidget(w)
        right.addStretch(1)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.chart, 1)
        lay.addLayout(right, 1)
        self.el.setValue(45)
        self.az.setValue(60)

    def retranslate(self) -> None:
        self.chart.labels = {d: tr(f"dir_{d}") for d in ("N", "E", "S", "W")}
        self._changed()

    def _changed(self, *_a) -> None:
        el, az = self.el.value(), self.az.value()
        self.el_lbl.setText(tr("ex_el_slider", el=el))
        self.az_lbl.setText(tr("ex_az_slider", az=az))
        self.chart.set_live(el, az)
        lines = [tr("ex_face", dir=tr(compass_key(az)), az=az)]
        if el >= 85:
            lines.append(tr("ex_overhead"))
        elif el < 1:
            lines.append(tr("ex_horizon"))
        else:
            fists = round(el / 10 * 2) / 2
            lines.append(tr("ex_look_up", el=el, fists=f"{fists:g}"))
        lines.append(f"<i>{tr('ex_fist_tip')}</i>")
        rng = slant_range_km(830, el)
        lines.append(tr("ex_range", d=num(rng)))
        weaker = (rng / 830) ** 2
        lines.append(tr("ex_strongest") if weaker < 1.15 else tr("ex_weaker", x=f"{weaker:.1f}"))
        if el < 20:
            lines.append(f"<span style='color:#CF222E'>{tr('ex_low_warn')}</span>")
        self.info.setText("<br><br>".join(lines))


# ====================================================================== radio
THINGS = [("thing_pitch", 20.0), ("thing_bus", 10.0), ("thing_car", 4.0), ("thing_door", 2.0),
          ("thing_bat", 0.9), ("thing_ruler", 0.3), ("thing_pencil", 0.15), ("thing_matchbox", 0.05)]


class WaveCanvas(QWidget):
    PX_PER_M = 55.0

    def __init__(self) -> None:
        super().__init__()
        self.wavelength = 2.17
        self.text_wave = ""
        self.text_antenna = ""
        self.setMinimumHeight(190)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        pal = self.palette()
        text = pal.windowText().color()
        k = self.PX_PER_M
        ground = h - 28
        # a person 1.7 m tall, for scale
        px = 24
        head = ground - 1.7 * k
        p.setPen(QPen(text, 2))
        p.drawEllipse(QPointF(px, head + 7), 7, 7)
        p.drawLine(QPointF(px, head + 14), QPointF(px, ground - 0.85 * k))
        p.drawLine(QPointF(px, ground - 0.85 * k), QPointF(px - 9, ground))
        p.drawLine(QPointF(px, ground - 0.85 * k), QPointF(px + 9, ground))
        p.drawLine(QPointF(px - 12, head + 32), QPointF(px + 12, head + 32))
        p.drawText(QPointF(px - 14, ground + 18), "1.7 m")
        # the wave
        x0 = 60
        mid = ground - 0.95 * k
        amp = min(38.0, 0.25 * self.wavelength * k + 6)
        path = QPainterPath(QPointF(x0, mid))
        lam_px = self.wavelength * k
        for x in range(x0, w - 10):
            path.lineTo(x, mid - amp * math.sin(2 * math.pi * (x - x0) / lam_px))
        p.setPen(QPen(SKY_BLUE, 2.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        # one wavelength marked
        if x0 + lam_px < w - 10:
            y = mid - amp - 14
            p.setPen(QPen(ACCENT, 2))
            p.drawLine(QPointF(x0, y), QPointF(x0 + lam_px, y))
            p.drawLine(QPointF(x0, y - 5), QPointF(x0, y + 5))
            p.drawLine(QPointF(x0 + lam_px, y - 5), QPointF(x0 + lam_px, y + 5))
            p.setPen(text)
            p.drawText(QPointF(x0 + 4, y - 6), self.text_wave)
        # a half-wave antenna at the same scale
        ant = 0.95 * self.wavelength / 2 * k
        p.setPen(QPen(GREEN, 5))
        p.drawLine(QPointF(x0, ground + 6), QPointF(x0 + ant, ground + 6))
        p.setPen(text)
        p.drawText(QPointF(min(x0 + ant + 8, w - 160), ground + 11), self.text_antenna)
        p.end()


class RadioExplorer(Explorer):
    PRESETS = [("ex_p_fm", 100.0), ("ex_p_meteor", 137.9), ("ex_p_iss", 145.8), ("ex_p_cubesat", 437.0),
               ("ex_p_gps", 1575.42), ("ex_p_wifi", 2450.0)]

    def __init__(self) -> None:
        super().__init__()
        self.canvas = WaveCanvas()
        self.slider = LogSlider(30, 3000)
        self.slider.valueChanged.connect(self._changed)
        self.slider_lbl = QLabel()
        grid = QGridLayout()
        self.buttons = []
        for i, (key, mhz) in enumerate(self.PRESETS):
            b = QPushButton()
            b.clicked.connect(lambda _c=False, mhz=mhz: self.slider.set_f(mhz))
            self.buttons.append((b, key, mhz))
            grid.addWidget(b, i // 3, i % 3)
        self.info = readout()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.canvas)
        lay.addWidget(self.slider_lbl)
        lay.addWidget(self.slider)
        lay.addLayout(grid)
        lay.addWidget(self.info)
        self.slider.set_f(137.9)

    def retranslate(self) -> None:
        self.slider_lbl.setText(tr("ex_freq_slider"))
        for b, key, mhz in self.buttons:
            b.setText(f"{tr(key)}\n{mhz:g} MHz")
        self._changed()

    def _changed(self, *_a) -> None:
        f = self.slider.value_f()
        lam = C_KM_S * 1000 / (f * 1e6)
        thing = min(THINGS, key=lambda t: abs(math.log(lam / t[1])))
        self.canvas.wavelength = lam
        self.canvas.text_wave = f"λ = {fmt_length(lam)}"
        self.canvas.text_antenna = tr("ex_antenna_short", a=fmt_length(0.95 * lam / 2))
        self.canvas.update()
        f_txt = f"{f:.1f}" if f < 1000 else num(f)
        self.info.setText("<br>".join([
            tr("ex_freq", f=f_txt),
            tr("ex_wave", l=fmt_length(lam), thing=tr(thing[0])),
            tr("ex_dipole", a=fmt_length(0.95 * lam / 2)),
            f"<i>{tr('ex_rule')}</i>"]))


# ==================================================================== doppler
class DopplerExplorer(Explorer):
    SATS = [("ex_p_meteor", 830.0, 137.9), ("ex_p_iss", 420.0, 145.8), ("ex_p_cubesat", 520.0, 437.0)]

    def __init__(self) -> None:
        super().__init__()
        self.sat_lbl = QLabel()
        self.sat_combo = QComboBox()
        self.sat_combo.currentIndexChanged.connect(self._recompute)
        self.play_btn = QPushButton()
        self.play_btn.clicked.connect(self._toggle_play)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 1000)
        self.slider.valueChanged.connect(self._show)
        self.chart = LineChart()
        self.chart.setMinimumHeight(220)
        self.info = readout()
        self.timer = QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self._advance)
        top = QHBoxLayout()
        top.addWidget(self.sat_lbl)
        top.addWidget(self.sat_combo)
        top.addWidget(self.play_btn)
        top.addStretch(1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(top)
        lay.addWidget(self.chart)
        lay.addWidget(self.slider)
        lay.addWidget(self.info)
        self.series = []
        self.slider.setValue(250)

    def hideEvent(self, e) -> None:
        self.timer.stop()
        self.play_btn.setText(tr("ex_play"))
        super().hideEvent(e)

    def retranslate(self) -> None:
        self.sat_lbl.setText(tr("ex_d_sat"))
        idx = max(0, self.sat_combo.currentIndex())
        self.sat_combo.blockSignals(True)
        self.sat_combo.clear()
        for key, h, f in self.SATS:
            self.sat_combo.addItem(f"{tr(key)} · {f:g} MHz · {num(h)} km")
        self.sat_combo.setCurrentIndex(idx)
        self.sat_combo.blockSignals(False)
        self.play_btn.setText(tr("ex_pause") if self.timer.isActive() else tr("ex_play"))
        self._recompute()

    def _recompute(self, *_a) -> None:
        _key, h, f = self.SATS[max(0, self.sat_combo.currentIndex())]
        rs = R_E + h
        v = speed_km_s(h)
        w = v / rs
        phi_max = math.acos(R_E / rs)
        self.series = []
        for i in range(201):
            phi = -phi_max + 2 * phi_max * i / 200
            x, y = rs * math.sin(phi), rs * math.cos(phi)
            dx, dy = x, y - R_E
            rng = math.hypot(dx, dy)
            vx, vy = v * math.cos(phi), -v * math.sin(phi)
            rdot = (dx * vx + dy * vy) / rng
            el = math.degrees(math.asin(max(-1.0, min(1.0, dy / rng))))
            shift = -rdot / C_KM_S * f * 1e6
            self.series.append(((phi + phi_max) / w, el, rng, rdot, shift))
        self.freq = f
        self.chart.set_data([s[0] / 60 for s in self.series], [s[4] / 1000 for s in self.series],
                            tr("ex_x_minutes"), tr("ex_y_khz"))
        self._show()

    def _toggle_play(self) -> None:
        if self.timer.isActive():
            self.timer.stop()
        else:
            if self.slider.value() >= 1000:
                self.slider.setValue(0)
            self.timer.start()
        self.play_btn.setText(tr("ex_pause") if self.timer.isActive() else tr("ex_play"))

    def _advance(self) -> None:
        v = self.slider.value() + 4
        if v >= 1000:
            v = 1000
            self.timer.stop()
            self.play_btn.setText(tr("ex_play"))
        self.slider.setValue(v)

    def _show(self, *_a) -> None:
        if not self.series:
            return
        i = round(self.slider.value() / 1000 * 200)
        t, el, rng, rdot, shift = self.series[i]
        self.chart.set_marker(t / 60)
        m, s = divmod(int(t), 60)
        lines = [tr("ex_d_time", t=f"{m}:{s:02d}"), tr("ex_d_el", el=f"{el:.0f}", d=num(rng))]
        if abs(rdot) < 0.15:
            lines.append(tr("ex_d_middle"))
        elif rdot < 0:
            lines.append(tr("ex_d_towards", v=f"{abs(rdot):.1f}"))
        else:
            lines.append(tr("ex_d_away", v=f"{abs(rdot):.1f}"))
        lines.append(tr("ex_d_shift", s=f"{shift / 1000:+.2f}", f=f"{self.freq + shift / 1e6:.4f}"))
        lines.append(f"<i>{tr('ex_d_note')}</i>")
        self.info.setText("<br>".join(lines))


# ======================================================================= gain
class SpectrumCanvas(AnimatedCanvas):
    """A pretend spectrum: how the Meteor signal looks at different gains."""

    def __init__(self) -> None:
        super().__init__(150)
        self.gain = 30.0
        self.rate = 1024000
        self.labels = {"overload": "", "signal": "", "hiss": ""}
        self.rnd = random.Random(3)
        self.setMinimumHeight(200)

    def model(self):
        g = self.gain
        antenna_noise = -105 + g
        radio_noise = -80 + (max(0.0, g - 40) * 4)       # overload above ~40 dB raises the floor
        floor = 10 * math.log10(10 ** (antenna_noise / 10) + 10 ** (radio_noise / 10))
        signal = -95 + g
        return floor, signal - floor

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor(14, 20, 30))
        floor, snr = self.model()
        top_db, bot_db = -20.0, -110.0

        def Y(db):
            return 10 + (top_db - db) / (top_db - bot_db) * (h - 30)

        span_khz = self.rate / 1000
        p.setPen(QPen(QColor(60, 70, 90), 1))
        for db in range(-100, -10, 20):
            p.drawLine(QPointF(0, Y(db)), QPointF(w, Y(db)))
        path = QPainterPath()
        for x in range(w):
            khz = (x / max(1, w - 1) - 0.5) * span_khz
            level = floor + self.rnd.gauss(0, 1.4)
            if snr > -10 and abs(khz) < 70:
                shape = math.cos(abs(khz) / 70 * math.pi / 2) ** 0.6
                level = 10 * math.log10(10 ** (level / 10) + 10 ** ((floor + snr * shape) / 10) * shape)
            if self.gain > 38:
                for spur in (-0.31, 0.18, 0.42):
                    if abs(khz - spur * span_khz) < span_khz * 0.004:
                        level = max(level, floor + (self.gain - 38) * 2.2)
            path.moveTo(x, Y(level)) if x == 0 else path.lineTo(x, Y(level))
        color = QColor(RED) if self.gain > 42 else QColor(GREEN) if 25 <= self.gain <= 40 else QColor(ACCENT)
        p.setPen(QPen(color, 1.6))
        p.drawPath(path)
        p.setPen(QColor(230, 230, 235))
        f = QFont(self.font())
        p.setFont(f)
        if snr > 1:
            p.drawText(QPointF(w / 2 - 40, Y(floor + snr) - 10), self.labels["signal"])
        p.drawText(QPointF(8, Y(floor) + 18), self.labels["hiss"])
        if self.gain > 42:
            p.setPen(RED)
            f.setBold(True)
            p.setFont(f)
            p.drawText(QPointF(w - 190, 26), self.labels["overload"])
        p.setPen(QColor(150, 155, 170))
        p.drawText(QPointF(4, h - 4), f"−{span_khz / 2000:.2f} MHz")
        p.drawText(QPointF(w / 2 - 30, h - 4), "137.9 MHz")
        p.drawText(QPointF(w - 70, h - 4), f"+{span_khz / 2000:.2f} MHz")
        p.end()


class GainExplorer(Explorer):
    def __init__(self) -> None:
        super().__init__()
        self.canvas = SpectrumCanvas()
        self.gain_lbl = QLabel()
        self.gain = QSlider(Qt.Orientation.Horizontal)
        self.gain.setRange(0, 496)
        self.gain.valueChanged.connect(self._changed)
        self.rate_lbl = QLabel()
        self.rate = QComboBox()
        for r in (1024000, 2048000, 2400000):
            self.rate.addItem(f"{r / 1e6:.3f} MHz", r)
        self.rate.currentIndexChanged.connect(self._changed)
        self.info = readout()
        row = QHBoxLayout()
        row.addWidget(self.gain_lbl)
        row.addWidget(self.gain, 1)
        row.addSpacing(12)
        row.addWidget(self.rate_lbl)
        row.addWidget(self.rate)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.canvas)
        lay.addLayout(row)
        lay.addWidget(self.info)
        self.gain.setValue(300)

    def retranslate(self) -> None:
        self.rate_lbl.setText(tr("ex_g_rate_label"))
        self.canvas.labels = {"overload": tr("ex_g_overload"), "signal": tr("ex_g_signal"), "hiss": tr("ex_g_hiss")}
        self._changed()

    def _changed(self, *_a) -> None:
        g = self.gain.value() / 10
        rate = self.rate.currentData() or 1024000
        self.canvas.gain, self.canvas.rate = g, rate
        _floor, snr = self.canvas.model()
        self.gain_lbl.setText(tr("ex_g_gain", g=f"{g:.1f}"))
        if g < 15:
            verdict = tr("ex_g_low")
        elif g < 25:
            verdict = tr("ex_g_ok")
        elif g <= 40:
            verdict = tr("ex_g_good")
        else:
            verdict = tr("ex_g_high")
        self.info.setText("<br>".join([
            tr("ex_g_snr", s=f"{snr:.1f}"), f"<b>{verdict}</b>",
            tr("ex_g_rate", r=f"{rate / 1e6:.3f}", n=num(rate)), f"<i>{tr('ex_g_sim')}</i>"]))
        self.canvas.update()


# ========================================================================= TLE
class TleExplorer(Explorer):
    COLORS = {"norad": "#E3772E", "epoch": "#8957E5", "incl": "#2EA043", "ecc": "#2F81F7", "mm": "#CF222E"}

    def __init__(self, store) -> None:
        super().__init__()
        self.store = store
        self.pick_lbl = QLabel()
        self.combo = QComboBox()
        self.combo.currentIndexChanged.connect(self._show)
        self.lines_lbl = QLabel()
        self.lines_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.lines_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lines_lbl.setStyleSheet("QLabel { background: rgba(127,127,127,0.12); padding: 8px; border-radius: 6px; }")
        self.info = readout()
        top = QHBoxLayout()
        top.addWidget(self.pick_lbl)
        top.addWidget(self.combo, 1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(top)
        lay.addWidget(self.lines_lbl)
        lay.addWidget(self.info)

    def retranslate(self) -> None:
        self.pick_lbl.setText(tr("tl_pick"))
        self.refresh()

    def refresh(self) -> None:
        from .satellites import CURATED
        current = self.combo.currentData()
        norads = [n for n in CURATED if n in self.store.lines]
        self.combo.blockSignals(True)
        self.combo.clear()
        for n in norads:
            self.combo.addItem(self.store.name(n), n)
        idx = self.combo.findData(current)
        self.combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.combo.blockSignals(False)
        self._show()

    def _span(self, text: str, kind: str) -> str:
        return f"<span style='color:{self.COLORS[kind]}; font-weight:bold'>{text}</span>"

    def _show(self, *_a) -> None:
        n = self.combo.currentData()
        if n is None or n not in self.store.lines:
            self.lines_lbl.setText(tr("tl_none"))
            self.info.setText("")
            return
        _name, l1, l2 = self.store.lines[n]
        l1, l2 = l1.ljust(69), l2.ljust(69)

        def esc(s):
            return s.replace(" ", "&nbsp;")

        c = self._span
        line1 = esc(l1[:2]) + c(esc(l1[2:7]), "norad") + esc(l1[7:18]) + c(esc(l1[18:32]), "epoch") + esc(l1[32:])
        line2 = esc(l2[:8]) + c(esc(l2[8:16]), "incl") + esc(l2[16:26]) + c(esc(l2[26:33]), "ecc") + \
            esc(l2[33:52]) + c(esc(l2[52:63]), "mm") + esc(l2[63:])
        self.lines_lbl.setText(f"<span style='font-family:Consolas,\"Courier New\",monospace'>{line1}<br>{line2}</span>")

        try:
            yy = int(l1[18:20])
            day = float(l1[20:32])
            year = 2000 + yy if yy < 57 else 1900 + yy
            epoch = datetime(year, 1, 1, tzinfo=timezone.utc) + timedelta(days=day - 1)
            incl = float(l2[8:16])
            ecc = float("0." + l2[26:33].strip())
            mm = float(l2[52:63])
        except ValueError:
            self.info.setText("")
            return
        age = (datetime.now(timezone.utc) - epoch).total_seconds() / 86400
        period_min = 1440 / mm
        a = (MU / (2 * math.pi * mm / 86400) ** 2) ** (1 / 3)
        if 95 < incl < 105:
            incl_desc = tr("tl_incl_polar")
        elif 50 < incl < 53:
            incl_desc = tr("tl_incl_iss")
        else:
            incl_desc = tr("tl_incl_gen")
        rows = [
            ("norad", tr("tl_norad", n=l1[2:7].strip())),
            ("epoch", tr("tl_epoch", date=epoch.strftime("%Y-%m-%d %H:%M"), age=f"{age:.1f}")),
            ("incl", tr("tl_incl", i=f"{incl:.1f}", desc=incl_desc)),
            ("ecc", tr("tl_ecc", e=f"{ecc:.4f}", desc=tr("tl_ecc_round") if ecc < 0.01 else tr("tl_ecc_oval"))),
            ("mm", tr("tl_mm", n=f"{mm:.2f}", t=f"{period_min:.0f}", h=num(a - R_E))),
        ]
        html = "".join(f"<p>{self._span('■', k)} {text}</p>" for k, text in rows)
        self.info.setText(html + f"<p><i>{tr('tl_hover')}</i></p>")


def make_explorer(kind: str, store=None) -> Explorer | None:
    if kind == "orbit":
        return OrbitExplorer()
    if kind == "sky":
        return SkyExplorer()
    if kind == "radio":
        return RadioExplorer()
    if kind == "doppler":
        return DopplerExplorer()
    if kind == "gain":
        return GainExplorer()
    if kind == "tle" and store is not None:
        return TleExplorer(store)
    return None
