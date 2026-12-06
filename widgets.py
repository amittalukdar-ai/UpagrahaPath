"""Custom drawings: the sky chart (polar plot) and a simple line chart."""

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

GREEN = QColor(46, 160, 67)
RED = QColor(207, 34, 46)
ACCENT = QColor(240, 180, 20)


class SkyChart(QWidget):
    """Looking up at the sky: centre = overhead, outer circle = horizon.

    North is at the top and east on the right, like most pass charts.
    """

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumSize(320, 320)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.track: list[tuple[float, float]] = []  # (elevation, azimuth)
        self.live: tuple[float, float] | None = None
        # Extra markers: (elevation, azimuth, radius, QColor, label or None)
        self.dots: list = []
        self.title = ""
        self.placeholder = ""
        self.labels = {"N": "N", "E": "E", "S": "S", "W": "W"}

    def set_track(self, points, title: str = "") -> None:
        self.track = list(points or [])
        self.title = title
        self.update()

    def set_dots(self, dots) -> None:
        self.dots = list(dots)
        self.update()

    def set_live(self, elevation: float | None, azimuth: float | None) -> None:
        if elevation is None or elevation < 0:
            self.live = None
        else:
            self.live = (elevation, azimuth)
        self.update()

    def _point(self, cx, cy, r, elevation, azimuth) -> QPointF:
        rr = r * (90.0 - max(0.0, min(90.0, elevation))) / 90.0
        a = math.radians(azimuth)
        return QPointF(cx + rr * math.sin(a), cy - rr * math.cos(a))

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        text = pal.color(pal.ColorRole.WindowText)
        grid = QColor(text)
        grid.setAlpha(70)
        highlight = pal.color(pal.ColorRole.Highlight)

        w, h = self.width(), self.height()
        top_pad = 28 if self.title else 8
        r = max(40.0, min(w, h - top_pad) / 2.0 - 44)
        cx, cy = w / 2.0, top_pad + (h - top_pad) / 2.0

        if self.title:
            f = QFont(self.font())
            f.setBold(True)
            p.setFont(f)
            p.setPen(text)
            p.drawText(QRectF(0, 4, w, 22), Qt.AlignmentFlag.AlignHCenter, self.title)
            p.setFont(self.font())

        # Rings at 0°, 30°, 60° elevation and the cross.
        p.setPen(QPen(grid, 1))
        for el in (0, 30, 60):
            rr = r * (90 - el) / 90
            p.drawEllipse(QPointF(cx, cy), rr, rr)
        p.drawLine(QPointF(cx - r, cy), QPointF(cx + r, cy))
        p.drawLine(QPointF(cx, cy - r), QPointF(cx, cy + r))
        p.setPen(QPen(grid.darker(120) if grid.lightness() > 128 else grid.lighter(160), 1))
        small = QFont(self.font())
        small.setPointSizeF(max(7.0, self.font().pointSizeF() - 1))
        p.setFont(small)
        for el in (30, 60):
            rr = r * (90 - el) / 90
            p.drawText(QPointF(cx + 4, cy - rr + 14), f"{el}°")

        # Direction labels (translated).
        p.setPen(text)
        p.setFont(self.font())
        fm = p.fontMetrics()

        def label(s, x, y):
            tw = fm.horizontalAdvance(s)
            p.drawText(QPointF(x - tw / 2.0, y + fm.ascent() / 2.5), s)

        label(self.labels["N"], cx, cy - r - 16)
        label(self.labels["S"], cx, cy + r + 18)
        e_w = fm.horizontalAdvance(self.labels["E"])
        w_w = fm.horizontalAdvance(self.labels["W"])
        label(self.labels["E"], cx + r + 8 + e_w / 2.0, cy)
        label(self.labels["W"], cx - r - 8 - w_w / 2.0, cy)

        if len(self.track) >= 2:
            path = QPainterPath()
            first = self._point(cx, cy, r, *self.track[0])
            path.moveTo(first)
            for el, az in self.track[1:]:
                path.lineTo(self._point(cx, cy, r, el, az))
            p.setPen(QPen(highlight, 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(GREEN)
            p.drawEllipse(first, 6, 6)
            p.setBrush(RED)
            p.drawEllipse(self._point(cx, cy, r, *self.track[-1]), 6, 6)
        elif self.placeholder and not self.dots:
            p.setPen(text)
            p.drawText(QRectF(cx - r, cy - 40, 2 * r, 80),
                       Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.placeholder)

        if self.dots:
            p.setPen(Qt.PenStyle.NoPen)
            labelled = []
            for el, az, radius, color, name in self.dots:
                pt = self._point(cx, cy, r, el, az)
                p.setBrush(color)
                p.drawEllipse(pt, radius, radius)
                if name:
                    labelled.append((pt, radius, name))
            p.setPen(text)
            for pt, radius, name in labelled:
                p.drawText(QPointF(pt.x() + radius + 3, pt.y() + 4), name)

        if self.live is not None:
            pt = self._point(cx, cy, r, *self.live)
            p.setPen(QPen(text, 1.5))
            p.setBrush(ACCENT)
            p.drawEllipse(pt, 8, 8)
        p.end()


class LineChart(QWidget):
    """Minimal line chart with axes and a zero line."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(220)
        self.xs: list[float] = []
        self.ys: list[float] = []
        self.x_label = ""
        self.y_label = ""
        self.marker: float | None = None  # x position of a highlighted point

    def set_data(self, xs, ys, x_label: str, y_label: str) -> None:
        self.xs, self.ys = list(xs), list(ys)
        self.x_label, self.y_label = x_label, y_label
        self.update()

    def set_marker(self, x: float | None) -> None:
        self.marker = x
        self.update()

    @staticmethod
    def _ticks(lo: float, hi: float, n: int = 5) -> list[float]:
        if hi <= lo:
            return [lo]
        raw = (hi - lo) / n
        mag = 10 ** math.floor(math.log10(raw))
        step = min((m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw), default=raw)
        start = math.ceil(lo / step) * step
        ticks = []
        v = start
        while v <= hi + 1e-9:
            ticks.append(round(v, 10))
            v += step
        return ticks

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        text = pal.color(pal.ColorRole.WindowText)
        grid = QColor(text)
        grid.setAlpha(50)
        line = pal.color(pal.ColorRole.Highlight)
        fm = p.fontMetrics()

        left, right, top, bottom = 64, 16, 12, 44
        w, h = self.width() - left - right, self.height() - top - bottom
        if w < 50 or h < 50:
            p.end()
            return
        if not self.xs:
            p.setPen(grid)
            p.drawRect(left, top, w, h)
            p.end()
            return

        x0, x1 = min(self.xs), max(self.xs)
        y0, y1 = min(self.ys + [0.0]), max(self.ys + [0.0])
        pad = (y1 - y0) * 0.08 or 1.0
        y0, y1 = y0 - pad, y1 + pad
        if x1 == x0:
            x1 = x0 + 1

        def X(v):
            return left + (v - x0) / (x1 - x0) * w

        def Y(v):
            return top + (y1 - v) / (y1 - y0) * h

        p.setPen(QPen(grid, 1))
        for ty in self._ticks(y0, y1):
            p.drawLine(QPointF(left, Y(ty)), QPointF(left + w, Y(ty)))
        p.setPen(text)
        for ty in self._ticks(y0, y1):
            s = f"{ty:g}"
            p.drawText(QPointF(left - 8 - fm.horizontalAdvance(s), Y(ty) + fm.ascent() / 2.5), s)
        for tx in self._ticks(x0, x1, 8):
            s = f"{tx:g}"
            p.drawText(QPointF(X(tx) - fm.horizontalAdvance(s) / 2, top + h + fm.height()), s)
        # zero line
        p.setPen(QPen(text, 1, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(left, Y(0)), QPointF(left + w, Y(0)))
        # axes labels
        p.setPen(text)
        p.drawText(QRectF(left, top + h + fm.height() + 4, w, fm.height() + 4),
                   Qt.AlignmentFlag.AlignHCenter, self.x_label)
        p.save()
        p.translate(14, top + h / 2)
        p.rotate(-90)
        p.drawText(QRectF(-h / 2, -fm.height() / 2 - 2, h, fm.height() + 4), Qt.AlignmentFlag.AlignHCenter, self.y_label)
        p.restore()
        # data
        path = QPainterPath()
        path.moveTo(X(self.xs[0]), Y(self.ys[0]))
        for x, y in zip(self.xs[1:], self.ys[1:]):
            path.lineTo(X(x), Y(y))
        p.setPen(QPen(line, 2.5))
        p.drawPath(path)
        if self.marker is not None and x0 <= self.marker <= x1:
            # interpolate y at the marker
            pts = list(zip(self.xs, self.ys))
            my = self.ys[-1]
            for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
                if xa <= self.marker <= xb and xb > xa:
                    my = ya + (yb - ya) * (self.marker - xa) / (xb - xa)
                    break
            p.setPen(QPen(ACCENT, 1.5, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(X(self.marker), top), QPointF(X(self.marker), top + h))
            p.setPen(QPen(text, 1.5))
            p.setBrush(ACCENT)
            p.drawEllipse(QPointF(X(self.marker), Y(my)), 7, 7)
        p.end()
