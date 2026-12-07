"""World map: where the satellites are now, where they go next, and day/night.

The map shows land and sea only (Natural Earth, public domain) - no
national borders are drawn.
"""

import json
import math
from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF, QTransform
from PySide6.QtWidgets import QSizePolicy, QWidget

from .resources import resource
from .widgets import ACCENT

EARTH_RADIUS_KM = 6371.0

# (west, east, south, north) in degrees
VIEWS = {
    "world": (-180.0, 180.0, -70.0, 80.0),
    "asia": (55.0, 145.0, -10.0, 50.0),
    "india": (64.0, 102.0, 4.0, 38.0),
}


def subsolar_point(when: datetime) -> tuple[float, float]:
    """Latitude/longitude where the Sun is straight overhead (low-precision formula, ~0.1°)."""
    jd = when.timestamp() / 86400.0 + 2440587.5
    n = jd - 2451545.0
    L = (280.460 + 0.9856474 * n) % 360.0
    g = math.radians((357.528 + 0.9856003 * n) % 360.0)
    lam = math.radians(L + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g))
    eps = math.radians(23.439 - 0.0000004 * n)
    dec = math.degrees(math.asin(math.sin(eps) * math.sin(lam)))
    ra = math.degrees(math.atan2(math.cos(eps) * math.sin(lam), math.cos(lam)))
    gmst = (280.46061837 + 360.98564736629 * n) % 360.0
    lon = (ra - gmst + 180.0) % 360.0 - 180.0
    return dec, lon


def footprint(lat: float, lon: float, height_km: float, points: int = 90) -> list[tuple[float, float]]:
    """Circle on Earth from which the satellite is above the horizon."""
    lam = math.acos(EARTH_RADIUS_KM / (EARTH_RADIUS_KM + max(height_km, 1.0)))
    la1, lo1 = math.radians(lat), math.radians(lon)
    out = []
    for i in range(points + 1):
        b = 2 * math.pi * i / points
        la2 = math.asin(math.sin(la1) * math.cos(lam) + math.cos(la1) * math.sin(lam) * math.cos(b))
        lo2 = lo1 + math.atan2(math.sin(b) * math.sin(lam) * math.cos(la1),
                               math.cos(lam) - math.sin(la1) * math.sin(la2))
        out.append((math.degrees(la2), (math.degrees(lo2) + 180.0) % 360.0 - 180.0))
    return out


def split_at_dateline(points):
    """Break a lat/lon line wherever it jumps across ±180° longitude."""
    segments, current = [], []
    for lat, lon in points:
        if current and abs(lon - current[-1][1]) > 180:
            segments.append(current)
            current = []
        current.append((lat, lon))
    if current:
        segments.append(current)
    return segments


class WorldMap(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumSize(480, 300)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.view = "asia"
        self.station = None  # (lat, lon, name)
        self.sats = []  # (lat, lon, name, selected)
        self.track_past = []
        self.track_future = []
        self.foot = []
        self.sun = None  # (lat, lon)
        self._land = QPainterPath()
        try:
            with open(resource("data", "world_land_110m.json"), "r", encoding="utf-8") as f:
                rings = json.load(f)["rings"]
            for ring in rings:
                self._land.addPolygon(QPolygonF([QPointF(x, -y) for x, y in ring]))
                self._land.closeSubpath()
        except (OSError, ValueError, KeyError):
            pass

    def set_view(self, view: str) -> None:
        if view in VIEWS:
            self.view = view
            self.update()

    def set_data(self, station, sats, track_past, track_future, foot, sun) -> None:
        self.station, self.sats = station, sats
        self.track_past, self.track_future, self.foot, self.sun = track_past, track_future, foot, sun
        self.update()

    # ---------------------------------------------------------- drawing
    def _geometry(self):
        west, east, south, north = VIEWS[self.view]
        dx, dy = east - west, north - south
        w, h = self.width() - 2, self.height() - 2
        scale = min(w / dx, h / dy)
        mw, mh = dx * scale, dy * scale
        x0 = (self.width() - mw) / 2
        y0 = (self.height() - mh) / 2
        return west, north, scale, QRectF(x0, y0, mw, mh)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        text = pal.color(pal.ColorRole.WindowText)
        dark = pal.color(pal.ColorRole.Window).lightness() < 128
        ocean = QColor(28, 52, 86) if dark else QColor(176, 206, 232)
        land = QColor(74, 92, 70) if dark else QColor(232, 228, 206)
        west, north, scale, rect = self._geometry()

        def to_px(lat, lon):
            return QPointF(rect.x() + (lon - west) * scale, rect.y() + (north - lat) * scale)

        p.fillRect(rect, ocean)
        p.save()
        p.setClipRect(rect)

        # Land (one path, drawn in degree units through a transform).
        tf = QTransform()
        tf.translate(rect.x() - west * scale, rect.y() + north * scale)
        tf.scale(scale, scale)
        p.setTransform(tf)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(land)
        p.drawPath(self._land)

        # Night side.
        if self.sun is not None:
            dec, sun_lon = self.sun
            dec = dec if abs(dec) > 0.1 else math.copysign(0.1, dec or 1.0)
            poly = QPolygonF()
            for i in range(0, 361, 2):
                lon = -180.0 + i
                lat = math.degrees(math.atan(-math.cos(math.radians(lon - sun_lon)) / math.tan(math.radians(dec))))
                poly.append(QPointF(lon, -lat))
            pole = 90.0 if dec < 0 else -90.0
            poly.append(QPointF(180.0, -pole))
            poly.append(QPointF(-180.0, -pole))
            p.setBrush(QColor(0, 0, 30, 70))
            p.drawPolygon(poly)
        p.resetTransform()

        # Latitude / longitude grid.
        step = 30 if self.view == "world" else 10
        grid = QColor(text)
        grid.setAlpha(45)
        p.setPen(QPen(grid, 1))
        vw, ve, vs, vn = VIEWS[self.view]
        small = QFont(self.font())
        small.setPointSizeF(max(7.0, self.font().pointSizeF() - 1.5))
        p.setFont(small)
        lon = math.ceil(vw / step) * step
        while lon <= ve:
            a, b = to_px(vn, lon), to_px(vs, lon)
            p.drawLine(a, b)
            p.drawText(QPointF(a.x() + 3, rect.bottom() - 4), f"{lon:.0f}°")
            lon += step
        lat = math.ceil(vs / step) * step
        while lat <= vn:
            a, b = to_px(lat, vw), to_px(lat, ve)
            p.drawLine(a, b)
            p.drawText(QPointF(rect.x() + 3, a.y() - 3), f"{lat:.0f}°")
            lat += step

        highlight = pal.color(pal.ColorRole.Highlight)

        def polyline(points, pen):
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            for seg in split_at_dateline(points):
                if len(seg) >= 2:
                    p.drawPolyline(QPolygonF([to_px(la, lo) for la, lo in seg]))

        if self.foot:
            polyline(self.foot, QPen(ACCENT, 2, Qt.PenStyle.DashLine))
        if self.track_past:
            polyline(self.track_past, QPen(highlight, 2, Qt.PenStyle.DotLine))
        if self.track_future:
            polyline(self.track_future, QPen(highlight, 2.5))

        p.setFont(self.font())
        for lat, lon, name, selected in self.sats:
            pt = to_px(lat, lon)
            p.setPen(QPen(text, 1))
            p.setBrush(ACCENT if selected else highlight)
            r = 7 if selected else 5
            p.drawEllipse(pt, r, r)
            p.setPen(text)
            p.drawText(QPointF(pt.x() + r + 3, pt.y() + 4), name)

        if self.station is not None:
            lat, lon, name = self.station
            pt = to_px(lat, lon)
            p.setPen(QPen(QColor(0, 0, 0), 1.5))
            p.setBrush(QColor(207, 34, 46))
            star = QPolygonF()
            for i in range(10):
                ang = math.pi / 2 + i * math.pi / 5
                rad = 9 if i % 2 == 0 else 4
                star.append(QPointF(pt.x() + rad * math.cos(ang), pt.y() - rad * math.sin(ang)))
            p.drawPolygon(star)
            f = QFont(self.font())
            f.setBold(True)
            p.setFont(f)
            p.setPen(text)
            p.drawText(QPointF(pt.x() + 11, pt.y() - 8), name)
        p.restore()

        p.setPen(QPen(grid, 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(rect)
        p.end()
