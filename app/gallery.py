"""Pictures tab: every pass UpagrahaPath recorded, with a simple explanation of
what each picture shows, and a 'make a shareable picture' button."""

import os
import re
from datetime import datetime

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontMetrics, QIcon, QImage, QImageReader, QPainter, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QFileDialog, QHBoxLayout, QLabel, QListView,
                               QListWidget, QListWidgetItem, QMessageBox, QPushButton, QScrollArea, QSplitter,
                               QStackedWidget, QVBoxLayout, QWidget)

from . import satdump as sd
from .config import documents_dir
from .fmt import fmt_date, fmt_time, local
from .i18n import tr
from .learn import LearnChips

THUMB = 190


def classify(path: str) -> tuple[int, str]:
    """(sort rank, picture kind) from SatDump's file name."""
    n = os.path.basename(path).lower()
    if "221" in n:
        return 0, "221"
    if "mcir" in n:
        return 1, "mcir"
    if "false" in n:
        return 2, "false"
    if re.search(r"(?<!\d)(125|321|123|654|554|453)(?!\d)", n):
        return 3, "color"
    if "thermal" in n or "temperature" in n or "temp" in n:
        return 4, "thermal"
    if "rgb" in n or "composite" in n:
        return 5, "composite"
    m = re.search(r"(?:msu[-_ ]?mr|channel|ch)[-_ ]?([1-6])(?!\d)", n)
    if m:
        return 10 + int(m.group(1)), f"ch{m.group(1)}"
    return 30, "other"


def is_corrected(path: str) -> bool:
    return "corrected" in os.path.basename(path).lower()


def is_projected(path: str) -> bool:
    n = os.path.basename(path).lower()
    return "proj" in n or n.endswith("_map.png") or "_map_" in n


def friendly(path: str) -> str:
    _rank, kind = classify(path)
    text = tr(f"pic_{kind}")
    if is_corrected(path):
        text += " · " + tr("pic_corrected")
    if is_projected(path):
        text += " · " + tr("pic_projected")
    return text


def sort_images(paths):
    return sorted(paths, key=lambda p: (classify(p)[0], is_projected(p), not is_corrected(p), os.path.basename(p)))


def thumbnail(path: str, size: int = THUMB) -> QPixmap:
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    s = reader.size()
    if s.isValid() and (s.width() > size or s.height() > size):
        s.scale(size, size, Qt.AspectRatioMode.KeepAspectRatio)
        reader.setScaledSize(s)
    img = reader.read()
    return QPixmap.fromImage(img) if not img.isNull() else QPixmap()


def share_dir() -> str:
    d = os.path.join(documents_dir(), "share")
    os.makedirs(d, exist_ok=True)
    return d


def make_share_image(src: str, out: str, title: str, line2: str, line3: str, icon: QIcon) -> bool:
    img = QImage(src)
    if img.isNull():
        return False
    if img.width() > 1600:
        img = img.scaledToWidth(1600, Qt.TransformationMode.SmoothTransformation)
    elif img.width() < 640:
        img = img.scaledToWidth(640, Qt.TransformationMode.SmoothTransformation)
    img = img.convertToFormat(QImage.Format.Format_RGB32)
    bar = max(96, img.width() // 11)
    canvas = QImage(img.width(), img.height() + bar, QImage.Format.Format_RGB32)
    canvas.fill(QColor(16, 22, 36))
    p = QPainter(canvas)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.drawImage(0, 0, img)
    pad = bar // 8
    logo = bar - 2 * pad
    p.drawPixmap(pad, img.height() + pad, icon.pixmap(logo, logo))
    x = 2 * pad + logo
    max_w = canvas.width() - x - pad

    def fitted(text: str, px: int, bold: bool):
        f = QFont()
        f.setBold(bold)
        while px > 9:
            f.setPixelSize(px)
            if QFontMetrics(f).horizontalAdvance(text) <= max_w:
                break
            px -= 1
        f.setPixelSize(px)
        return f, QFontMetrics(f).elidedText(text, Qt.TextElideMode.ElideRight, max_w)

    for text, size, bold, y, color in ((title, 0.24, True, 0.36, QColor(255, 255, 255)),
                                       (line2, 0.17, False, 0.62, QColor(255, 255, 255)),
                                       (line3, 0.14, False, 0.86, QColor(170, 182, 205))):
        f, shown = fitted(text, int(bar * size), bold)
        p.setFont(f)
        p.setPen(color)
        p.drawText(x, img.height() + int(bar * y), shown)
    p.end()
    return canvas.save(out, "JPG", 90)


class ImageViewer(QDialog):
    def __init__(self, parent, path: str, title: str, explanation: str) -> None:
        super().__init__(parent)
        self.path = path
        self.setWindowTitle(title)
        self.resize(1000, 760)
        self.fit = True
        self.pix = QPixmap(path)
        v = QVBoxLayout(self)
        cap = QLabel(f"<b>{title}</b> — {explanation}")
        cap.setWordWrap(True)
        v.addWidget(cap)
        self.scroll = QScrollArea()
        self.scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.img = QLabel()
        self.img.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.scroll.setWidget(self.img)
        self.scroll.setWidgetResizable(False)
        v.addWidget(self.scroll, 1)
        row = QHBoxLayout()
        self.fit_btn = QPushButton(tr("pic_actual"))
        self.fit_btn.clicked.connect(self._toggle)
        row.addWidget(self.fit_btn)
        open_btn = QPushButton(tr("pic_open_app"))
        open_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(path)))
        row.addWidget(open_btn)
        row.addStretch(1)
        close = QPushButton(tr("ln_close"))
        close.clicked.connect(self.accept)
        row.addWidget(close)
        v.addLayout(row)

    def _toggle(self) -> None:
        self.fit = not self.fit
        self.fit_btn.setText(tr("pic_actual") if self.fit else tr("pic_fit"))
        self._show()

    def _show(self) -> None:
        if self.pix.isNull():
            return
        if self.fit:
            vp = self.scroll.viewport().size()
            pm = self.pix.scaled(vp.width() - 4, vp.height() - 4, Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
        else:
            pm = self.pix
        self.img.setPixmap(pm)
        self.img.resize(pm.size())

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self._show()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        if self.fit:
            self._show()


class PicturesTab(QWidget):
    def __init__(self, main) -> None:
        super().__init__()
        self.main = main
        self.settings = main.settings
        m = main
        outer = QVBoxLayout(self)
        outer.addWidget(m._tip("tip_pictures"))
        self.stack = QStackedWidget()
        outer.addWidget(self.stack, 1)

        empty = QWidget()
        ev = QVBoxLayout(empty)
        ev.addStretch(1)
        self.empty_lbl = QLabel()
        self.empty_lbl.setWordWrap(True)
        self.empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ev.addWidget(self.empty_lbl)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(m._button("pic_go_receive", lambda: m.go_tab("receive")))
        row.addWidget(m._button("pic_add_folder", self.add_folder))
        row.addStretch(1)
        ev.addLayout(row)
        ev.addStretch(2)
        self.stack.addWidget(empty)

        full = QWidget()
        fv = QVBoxLayout(full)
        fv.setContentsMargins(0, 0, 0, 0)
        split = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addWidget(m._label("pic_passes"))
        self.pass_list = QListWidget()
        self.pass_list.currentRowChanged.connect(self._on_pass)
        lv.addWidget(self.pass_list, 1)
        lv.addWidget(m._button("pic_add_folder", self.add_folder))
        lv.addWidget(m._button("pic_refresh", lambda: self.refresh()))
        split.addWidget(left)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        self.pass_info = QLabel()
        self.pass_info.setWordWrap(True)
        rv.addWidget(self.pass_info)
        self.thumbs = QListWidget()
        self.thumbs.setViewMode(QListView.ViewMode.IconMode)
        self.thumbs.setIconSize(QSize(THUMB, THUMB))
        self.thumbs.setGridSize(QSize(THUMB + 24, THUMB + 56))
        self.thumbs.setResizeMode(QListView.ResizeMode.Adjust)
        self.thumbs.setMovement(QListView.Movement.Static)
        self.thumbs.setWordWrap(True)
        self.thumbs.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.thumbs.currentItemChanged.connect(lambda *_: self._on_pic())
        self.thumbs.itemDoubleClicked.connect(lambda *_: self.view())
        rv.addWidget(self.thumbs, 1)
        self.caption = QLabel()
        self.caption.setWordWrap(True)
        self.caption.setTextFormat(Qt.TextFormat.RichText)
        rv.addWidget(self.caption)
        row = QHBoxLayout()
        for key, slot in (("pic_view", self.view), ("pic_share", self.share), ("rx_open_folder", self.open_folder)):
            row.addWidget(m._button(key, slot))
        row.addStretch(1)
        rv.addLayout(row)
        rv.addWidget(LearnChips(["channels", "composite", "lrpt"]))
        split.addWidget(right)
        split.setStretchFactor(1, 1)
        split.setSizes([280, 900])
        fv.addWidget(split)
        self.stack.addWidget(full)
        self.folders: list[str] = []

    def retranslate(self) -> None:
        self.empty_lbl.setText(tr("pic_empty"))
        self.refresh()

    # ------------------------------------------------------------ folders
    def _all_folders(self) -> list[str]:
        out = []
        base = sd.passes_dir()
        try:
            for name in os.listdir(base):
                path = os.path.join(base, name)
                if os.path.isdir(path):
                    out.append(path)
        except OSError:
            pass
        out.sort(reverse=True)
        extra = [p for p in self.settings.get("pic_folders", []) if os.path.isdir(p)]
        return out + extra

    def refresh(self, select: str | None = None) -> None:
        current = select or (self.folders[self.pass_list.currentRow()]
                             if 0 <= self.pass_list.currentRow() < len(self.folders) else None)
        self.folders = []
        self.pass_list.blockSignals(True)
        self.pass_list.clear()
        extra = set(self.settings.get("pic_folders", []))
        for folder in self._all_folders():
            meta = sd.read_meta(folder)
            n = len(sd.find_images(folder))
            if not meta and not n:
                continue
            self.folders.append(folder)
            if meta.get("rise"):
                try:
                    rise = datetime.fromisoformat(meta["rise"])
                    when = f"{fmt_date(rise)} {fmt_time(rise)}"
                except ValueError:
                    when = ""
                text = f"{meta.get('satellite', '?')}\n{when} · {tr('pic_count', n=n)}"
            else:
                text = f"{'📁 ' if folder in extra else ''}{os.path.basename(folder)}\n{tr('pic_count', n=n)}"
            self.pass_list.addItem(text)
        self.pass_list.blockSignals(False)
        self.stack.setCurrentIndex(1 if self.folders else 0)
        if not self.folders:
            return
        row = self.folders.index(current) if current in self.folders else 0
        self.pass_list.setCurrentRow(row)
        self._on_pass(row)

    def add_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self, tr("pic_add_folder"), documents_dir())
        if not path:
            return
        folders = list(self.settings.get("pic_folders", []))
        if path not in folders:
            folders.append(path)
            self.settings["pic_folders"] = folders
            self.settings.save()
        self.refresh(select=path)

    def _folder(self) -> str | None:
        row = self.pass_list.currentRow()
        return self.folders[row] if 0 <= row < len(self.folders) else None

    def _on_pass(self, _row: int) -> None:
        folder = self._folder()
        self.thumbs.clear()
        self.caption.setText("")
        if folder is None:
            return
        meta = sd.read_meta(folder)
        images = sort_images(sd.find_images(folder))
        if meta:
            snr = meta.get("peak_snr")
            self.pass_info.setText(tr("pic_pass_info", sat=meta.get("satellite", "?"),
                                      el=f"{meta.get('max_elevation', 0):.0f}",
                                      freq=f"{float(meta.get('frequency_mhz', 137.9)):.3f}",
                                      snr=f"{snr:.1f} dB" if isinstance(snr, (int, float)) else "—"))
        else:
            self.pass_info.setText(folder)
        if not images:
            errors = meta.get("errors") or []
            self.caption.setText(tr(errors[0]) if errors else tr("pic_none_in_pass"))
        for path in images:
            item = QListWidgetItem(QIcon(thumbnail(path)), friendly(path))
            item.setData(Qt.ItemDataRole.UserRole, path)
            item.setToolTip(os.path.basename(path))
            self.thumbs.addItem(item)
        if images:
            self.thumbs.setCurrentRow(0)

    def _path(self) -> str | None:
        item = self.thumbs.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def _explain(self, path: str) -> str:
        _rank, kind = classify(path)
        text = tr(f"pic_{kind}_x")
        if is_corrected(path):
            text += " " + tr("pic_corrected_x")
        return text

    def _on_pic(self) -> None:
        path = self._path()
        if path is None:
            return
        self.caption.setText(f"<b>{friendly(path)}</b> — {self._explain(path)}"
                             f"<br><small>{os.path.basename(path)}</small>")

    def view(self) -> None:
        path = self._path()
        if path:
            ImageViewer(self, path, friendly(path), self._explain(path)).exec()

    def open_folder(self) -> None:
        folder = self._folder()
        if folder:
            QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    def share(self) -> None:
        path = self._path()
        folder = self._folder()
        if not path or not folder:
            QMessageBox.information(self, tr("app_title"), tr("pic_pick_first"))
            return
        meta = sd.read_meta(folder)
        sat = meta.get("satellite") or os.path.basename(folder)
        when = ""
        if meta.get("rise"):
            try:
                when = local(datetime.fromisoformat(meta["rise"])).strftime("%d-%m-%Y %H:%M")
            except ValueError:
                pass
        station = self.settings.get("station_name", "UpagrahaPath Ground Station")
        title = f"{sat} · {friendly(path)}"
        line2 = " · ".join(x for x in (when, tr("pic_received_by", station=station)) if x)
        line3 = tr("pic_share_footer")
        out = os.path.join(share_dir(), f"{os.path.basename(folder)}_{sd.safe_name(classify(path)[1])}.jpg")
        if make_share_image(path, out, title, line2, line3, self.main.icon):
            box = QMessageBox(self)
            box.setWindowTitle(tr("pic_share"))
            box.setText(tr("pic_shared", path=out))
            open_btn = box.addButton(tr("rx_open_folder"), QMessageBox.ButtonRole.ActionRole)
            box.addButton(QMessageBox.StandardButton.Ok)
            box.exec()
            if box.clickedButton() is open_btn:
                QDesktopServices.openUrl(QUrl.fromLocalFile(share_dir()))
        else:
            QMessageBox.warning(self, tr("pic_share"), tr("pic_share_failed"))
