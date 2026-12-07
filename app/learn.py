"""The learning layer.

* InfoButton - the small (i) next to every value. Hover: one-line meaning.
  Click: a card with a simple explanation and an everyday comparison, which
  can be read in Assamese, English or Hindi side by side.
* LearnTab - chapters made of those same cards, a hands-on experiment, and a
  short quiz each. Progress (chapters read, quizzes passed) is saved.

All lesson text is in learn/<lang>.json:
    concepts: {id: {t: title, s: one line, b: simple explanation, e: everyday comparison}}
    chapters: {id: {t: title, h: opening paragraph}}
    quiz:     {id: {q: question, a: [right answer, wrong, wrong], w: why}}
    facts:    ["Did you know...", ...]
"""

import json
import random

from PySide6.QtCore import QPointF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QDialog, QFrame, QHBoxLayout, QLabel, QListWidget, QProgressBar,
                               QPushButton, QRadioButton, QScrollArea, QSizePolicy, QStackedWidget, QTextBrowser,
                               QToolButton, QVBoxLayout, QWidget)

from .explorers import make_explorer
from .i18n import LANGUAGES, T, tr
from .resources import resource

# (chapter id, concept ids, explorer, (tab to open, button text key) or None)
CHAPTERS = [
    ("start", [], None, None),
    ("orbits", ["orbit", "altitude", "period", "inclination"], "orbit", None),
    ("sky", ["elevation", "azimuth", "min_elevation", "coordinates"], "sky", ("sky", "ln_go_sky")),
    ("pass", ["pass", "rise_set", "max_elevation", "duration", "quality"], None, ("passes", "ln_go_passes")),
    ("radio", ["frequency", "wavelength", "antenna"], "radio", None),
    ("doppler", ["doppler", "range", "range_rate"], "doppler", ("doppler", "ln_go_doppler")),
    ("tle", ["tle", "norad", "tle_age"], "tle", None),
    ("sdr", ["sdr", "gain", "sample_rate", "bias_tee", "driver"], "gain", ("receive", "ln_go_receive")),
    ("pictures", ["lrpt", "satdump", "pipeline", "snr", "channels", "composite"], None, ("pictures", "ln_go_pictures")),
    ("map", ["ground_track", "footprint", "terminator", "space_objects"], None, ("map", "ln_go_map")),
]
QUIZ_COUNT = 3
THINK_STYLE = ("QLabel { background: rgba(240, 180, 20, 0.16); border-left: 4px solid #f0b414;"
               " border-radius: 4px; padding: 6px 8px; }")
CARD_STYLE = "#conceptCard { border: 1px solid rgba(127,127,127,0.35); border-radius: 8px; }"

MAIN = None  # the main window, set at start-up, so a card can open its lesson


def tr_in(lang: str, key: str, **kw) -> str:
    """Translate into a chosen language (not necessarily the app's language)."""
    text = T.tables.get(lang, {}).get(key) or T.tables.get("en", {}).get(key) or key
    try:
        return text.format(**kw) if kw else text
    except (KeyError, IndexError, ValueError):
        return text


class LearnContent:
    def __init__(self) -> None:
        self.data: dict[str, dict] = {}
        for code, _ in LANGUAGES:
            try:
                with open(resource("learn", f"{code}.json"), "r", encoding="utf-8") as f:
                    self.data[code] = json.load(f)
            except (OSError, ValueError):
                self.data[code] = {}

    def _get(self, section: str, item: str, lang: str | None) -> dict:
        lang = lang or T.lang
        en = self.data.get("en", {}).get(section, {}).get(item) or {}
        local = self.data.get(lang, {}).get(section, {}).get(item) or {}
        return {**en, **local}

    def concept(self, cid: str, lang: str | None = None) -> dict:
        c = self._get("concepts", cid, lang)
        return {"t": c.get("t", cid), "s": c.get("s", ""), "b": c.get("b", ""), "e": c.get("e", "")}

    def chapter(self, chid: str, lang: str | None = None) -> dict:
        c = self._get("chapters", chid, lang)
        return {"t": c.get("t", chid), "h": c.get("h", "")}

    def quiz(self, qid: str, lang: str | None = None) -> dict:
        return self._get("quiz", qid, lang)

    def facts(self, lang: str | None = None) -> list:
        return self.data.get(lang or T.lang, {}).get("facts") or self.data.get("en", {}).get("facts") or []


LC = LearnContent()


def chapter_of(cid: str) -> int | None:
    for i, ch in enumerate(CHAPTERS):
        if cid in ch[1]:
            return i
    return None


# ------------------------------------------------------------ retranslation
_LIVE: list = []


def register(obj) -> None:
    _LIVE.append(obj)


def retranslate_all() -> None:
    alive = []
    for obj in _LIVE:
        try:
            obj.retranslate()
            alive.append(obj)
        except RuntimeError:  # the widget was deleted
            pass
    _LIVE[:] = alive


# --------------------------------------------------------------------- icon
_ICONS: dict[int, QIcon] = {}


def info_icon(size: int = 18) -> QIcon:
    if size not in _ICONS:
        pm = QPixmap(size * 2, size * 2)
        pm.setDevicePixelRatio(2.0)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(47, 129, 247))
        p.drawEllipse(QPointF(size / 2, size / 2), size / 2 - 1, size / 2 - 1)
        p.setBrush(Qt.GlobalColor.white)
        p.drawEllipse(QPointF(size / 2, size * 0.29), size * 0.08, size * 0.08)
        p.drawRoundedRect(int(size * 0.42), int(size * 0.42), max(2, int(size * 0.16)), int(size * 0.36), 1, 1)
        p.end()
        _ICONS[size] = QIcon(pm)
    return _ICONS[size]


def open_concept(cid: str, parent=None) -> None:
    ConceptDialog(parent or MAIN, cid).exec()


class InfoButton(QToolButton):
    """The (i) next to a value."""

    def __init__(self, cid: str, parent=None) -> None:
        super().__init__(parent)
        self.cid = cid
        self.setIcon(info_icon())
        self.setIconSize(QSize(18, 18))
        self.setAutoRaise(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(lambda: open_concept(self.cid, self.window()))
        register(self)
        self.retranslate()

    def retranslate(self) -> None:
        self.setToolTip(f"{LC.concept(self.cid)['s']}\n{tr('ln_click_more')}")


class LearnChips(QWidget):
    """'Learn: (i) Elevation (i) Azimuth ...' under a screen."""

    def __init__(self, cids, parent=None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.lbl = QLabel()
        lay.addWidget(self.lbl)
        self.chips = []
        for cid in cids:
            b = QPushButton()
            b.setIcon(info_icon(16))
            b.setFlat(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _c=False, cid=cid: open_concept(cid, self.window()))
            lay.addWidget(b)
            self.chips.append((b, cid))
        lay.addStretch(1)
        register(self)
        self.retranslate()

    def retranslate(self) -> None:
        self.lbl.setText(tr("ln_learn_more"))
        for b, cid in self.chips:
            c = LC.concept(cid)
            b.setText(c["t"])
            b.setToolTip(c["s"])


def label_with_info(text_label: QLabel, cid: str) -> QWidget:
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(2)
    h.addWidget(text_label)
    h.addWidget(InfoButton(cid))
    h.addStretch(1)
    return w


# -------------------------------------------------------------------- cards
def wrap_label(rich: bool = False) -> QLabel:
    lbl = QLabel()
    lbl.setWordWrap(True)
    lbl.setTextFormat(Qt.TextFormat.RichText if rich else Qt.TextFormat.PlainText)
    lbl.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
    lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return lbl


class ConceptCard(QFrame):
    def __init__(self, cid: str, lang: str | None = None) -> None:
        super().__init__()
        self.cid = cid
        self.lang = lang
        self.setObjectName("conceptCard")
        self.setStyleSheet(CARD_STYLE)
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(info_icon(22).pixmap(22, 22))
        top.addWidget(icon)
        self.title = QLabel()
        top.addWidget(self.title, 1)
        self.langs = QLabel()
        self.langs.setTextFormat(Qt.TextFormat.RichText)
        self.langs.linkActivated.connect(self.set_lang)
        top.addWidget(self.langs)
        v.addLayout(top)
        self.short = wrap_label()
        self.body = wrap_label()
        self.think = wrap_label(rich=True)
        self.think.setStyleSheet(THINK_STYLE)
        for w in (self.short, self.body, self.think):
            v.addWidget(w)
        v.addStretch(1)

    def set_lang(self, lang: str) -> None:
        self.lang = lang
        self.render()

    def render(self) -> None:
        lang = self.lang or T.lang
        c = LC.concept(self.cid, lang)
        base = QFont(self.font())
        tf = QFont(base)
        tf.setBold(True)
        tf.setPointSizeF(base.pointSizeF() + 3)
        self.title.setFont(tf)
        sf = QFont(base)
        sf.setBold(True)
        self.short.setFont(sf)
        self.title.setText(c["t"])
        self.short.setText(c["s"])
        self.body.setText(c["b"])
        self.think.setText(f"💡 <b>{tr_in(lang, 'ln_think')}</b> {c['e']}")
        self.think.setVisible(bool(c["e"]))
        links = []
        for code, name in LANGUAGES:
            links.append(f"<b>{name}</b>" if code == lang else f"<a href='{code}'>{name}</a>")
        self.langs.setText(" · ".join(links))
        self.langs.setToolTip(tr_in(lang, "ln_read_in"))


class ConceptDialog(QDialog):
    def __init__(self, parent, cid: str) -> None:
        super().__init__(parent)
        self.cid = cid
        self.setMinimumWidth(560)
        v = QVBoxLayout(self)
        self.card = ConceptCard(cid, T.lang)
        self.card.render()
        v.addWidget(self.card)
        row = QHBoxLayout()
        idx = chapter_of(cid)
        if idx is not None and MAIN is not None:
            lesson = QPushButton(tr("ln_open_lesson"))
            lesson.clicked.connect(self._open_lesson)
            row.addWidget(lesson)
        row.addStretch(1)
        close = QPushButton(tr("ln_close"))
        close.setDefault(True)
        close.clicked.connect(self.accept)
        row.addWidget(close)
        v.addLayout(row)
        self.setWindowTitle(LC.concept(cid)["t"])

    def _open_lesson(self) -> None:
        self.accept()
        if MAIN is not None:
            MAIN.open_lesson_for(self.cid)


# --------------------------------------------------------------------- quiz
class QuizBox(QFrame):
    def __init__(self, tab, chid: str) -> None:
        super().__init__()
        self.tab = tab
        self.chid = chid
        self.setObjectName("conceptCard")
        self.setStyleSheet(CARD_STYLE)
        v = QVBoxLayout(self)
        self.header = QLabel()
        v.addWidget(self.header)
        self.items = []
        for n in range(1, QUIZ_COUNT + 1):
            qid = f"{chid}_{n}"
            q_lbl = wrap_label()
            v.addWidget(q_lbl)
            order = [0, 1, 2]
            random.Random(qid).shuffle(order)
            group = QButtonGroup(self)
            radios = []
            for pos, original in enumerate(order):
                rb = QRadioButton()
                group.addButton(rb, original)
                v.addWidget(rb)
                radios.append((rb, original))
            fb = wrap_label()
            fb.hide()
            v.addWidget(fb)
            self.items.append((qid, q_lbl, group, radios, fb))
        row = QHBoxLayout()
        self.check_btn = QPushButton()
        self.check_btn.clicked.connect(self.check)
        row.addWidget(self.check_btn)
        self.result = wrap_label()
        row.addWidget(self.result, 1)
        v.addLayout(row)

    def retranslate(self) -> None:
        f = QFont(self.font())
        f.setBold(True)
        f.setPointSizeF(f.pointSizeF() + 2)
        self.header.setFont(f)
        self.header.setText(tr("ln_quiz"))
        bold = QFont(self.font())
        bold.setBold(True)
        for n, (qid, q_lbl, _group, radios, fb) in enumerate(self.items, 1):
            q = LC.quiz(qid)
            q_lbl.setFont(bold)
            q_lbl.setText(f"{n}. {q.get('q', '')}")
            answers = q.get("a", ["", "", ""])
            for rb, original in radios:
                rb.setText(answers[original] if original < len(answers) else "")
            if fb.isVisible():
                self._feedback(qid, _group, fb)
        self.check_btn.setText(tr("ln_check"))
        if self.result.text():
            self.check()

    def _feedback(self, qid, group, fb) -> bool:
        ok = group.checkedId() == 0
        why = LC.quiz(qid).get("w", "")
        mark = tr("ln_right") if ok else tr("ln_wrong")
        fb.setText(f"{'✓' if ok else '✗'} {mark} {why}")
        fb.setStyleSheet(f"QLabel {{ color: {'#2EA043' if ok else '#CF222E'}; }}")
        fb.show()
        return ok

    def check(self) -> None:
        right = 0
        for qid, _q, group, _radios, fb in self.items:
            if group.checkedId() == -1:
                fb.setText(tr("ln_pick_one"))
                fb.setStyleSheet("")
                fb.show()
                continue
            right += self._feedback(qid, group, fb)
        if right == len(self.items):
            self.result.setText(tr("ln_quiz_all"))
            self.tab.mark_quiz(self.chid)
        else:
            self.result.setText(tr("ln_quiz_some", ok=right, n=len(self.items)))


# ---------------------------------------------------------------- chapters
class ChapterPage(QScrollArea):
    def __init__(self, tab, index: int) -> None:
        super().__init__()
        self.tab = tab
        self.index = index
        chid, cids, explorer, action = CHAPTERS[index]
        self.chid = chid
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setSpacing(10)
        self.number = QLabel()
        self.number.setStyleSheet("QLabel { color: gray; }")
        self.title = QLabel()
        self.title.setWordWrap(True)
        self.hook = wrap_label()
        v.addWidget(self.number)
        v.addWidget(self.title)
        v.addWidget(self.hook)
        self.action_btn = None
        if action:
            self.action_btn = QPushButton()
            self.action_btn.clicked.connect(lambda: tab.main.go_tab(action[0]))
            row = QHBoxLayout()
            row.addWidget(self.action_btn)
            row.addStretch(1)
            v.addLayout(row)
        self.explorer = make_explorer(explorer, tab.main.store) if explorer else None
        self.try_lbl = None
        if self.explorer is not None:
            box = QFrame()
            box.setObjectName("conceptCard")
            box.setStyleSheet(CARD_STYLE)
            bv = QVBoxLayout(box)
            self.try_lbl = QLabel()
            bv.addWidget(self.try_lbl)
            bv.addWidget(self.explorer)
            v.addWidget(box)
        self.ideas = QLabel()
        v.addWidget(self.ideas)
        self.cards = {}
        for cid in cids:
            card = ConceptCard(cid)
            self.cards[cid] = card
            v.addWidget(card)
        self.quiz = QuizBox(tab, chid)
        v.addWidget(self.quiz)
        nav = QHBoxLayout()
        self.prev_btn = QPushButton()
        self.prev_btn.clicked.connect(lambda: tab.show_chapter(index - 1))
        self.read_btn = QPushButton()
        self.read_btn.clicked.connect(lambda: tab.mark_read(chid))
        self.next_btn = QPushButton()
        self.next_btn.clicked.connect(self._next)
        nav.addWidget(self.prev_btn)
        nav.addStretch(1)
        nav.addWidget(self.read_btn)
        nav.addWidget(self.next_btn)
        v.addLayout(nav)
        v.addStretch(1)
        self.prev_btn.setVisible(index > 0)
        self.next_btn.setVisible(index < len(CHAPTERS) - 1)
        self.setWidget(inner)

    def _next(self) -> None:
        self.tab.mark_read(self.chid)
        self.tab.show_chapter(self.index + 1)

    def retranslate(self) -> None:
        ch = LC.chapter(self.chid)
        base = QFont(self.font())
        tf = QFont(base)
        tf.setBold(True)
        tf.setPointSizeF(base.pointSizeF() + 6)
        self.title.setFont(tf)
        bold = QFont(base)
        bold.setBold(True)
        bold.setPointSizeF(base.pointSizeF() + 1)
        self.number.setText(tr("ln_chapter_n", n=self.index, total=len(CHAPTERS) - 1))
        self.title.setText(ch["t"])
        self.hook.setText(ch["h"])
        if self.action_btn is not None:
            self.action_btn.setText(tr(CHAPTERS[self.index][3][1]))
        if self.try_lbl is not None:
            self.try_lbl.setFont(bold)
            self.try_lbl.setText(tr("ln_try"))
            self.explorer.retranslate()
        self.ideas.setFont(bold)
        self.ideas.setText(tr("ln_ideas"))
        for card in self.cards.values():
            card.lang = None
            card.render()
        self.quiz.retranslate()
        self.prev_btn.setText(tr("ln_prev"))
        self.next_btn.setText(tr("ln_next"))
        self.update_read()

    def update_read(self) -> None:
        done = self.chid in self.tab.settings.get("learn_read", [])
        self.read_btn.setText(tr("ln_marked") if done else tr("ln_mark_read"))
        self.read_btn.setEnabled(not done)

    def scroll_to(self, cid: str) -> None:
        card = self.cards.get(cid)
        if card is not None:
            self.ensureWidgetVisible(card, 0, 40)


class LearnTab(QWidget):
    def __init__(self, main) -> None:
        super().__init__()
        self.main = main
        self.settings = main.settings
        self._fact = random.randrange(10_000)
        outer = QHBoxLayout(self)

        left = QVBoxLayout()
        self.progress_lbl = QLabel()
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setMaximumHeight(10)
        self.chapter_list = QListWidget()
        self.chapter_list.currentRowChanged.connect(self._on_row)
        left.addWidget(self.progress_lbl)
        left.addWidget(self.progress)
        left.addWidget(self.chapter_list, 1)
        fact = QFrame()
        fact.setObjectName("conceptCard")
        fact.setStyleSheet(CARD_STYLE)
        fv = QVBoxLayout(fact)
        self.fact_title = QLabel()
        self.fact_lbl = wrap_label()
        self.fact_btn = QPushButton()
        self.fact_btn.clicked.connect(self.next_fact)
        fv.addWidget(self.fact_title)
        fv.addWidget(self.fact_lbl)
        fv.addWidget(self.fact_btn, 0, Qt.AlignmentFlag.AlignRight)
        left.addWidget(fact)
        lw = QWidget()
        lw.setLayout(left)
        lw.setMaximumWidth(330)
        lw.setMinimumWidth(240)
        outer.addWidget(lw)

        self.stack = QStackedWidget()
        start = QWidget()
        sv = QVBoxLayout(start)
        sv.setContentsMargins(0, 0, 0, 0)
        self.guide_browser = QTextBrowser()
        self.guide_browser.setOpenExternalLinks(True)
        sv.addWidget(self.guide_browser, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        self.start_next = QPushButton()
        self.start_next.clicked.connect(lambda: (self.mark_read("start"), self.show_chapter(1)))
        row.addWidget(self.start_next)
        sv.addLayout(row)
        self.stack.addWidget(start)
        self.pages = [None]
        for i in range(1, len(CHAPTERS)):
            page = ChapterPage(self, i)
            self.pages.append(page)
            self.stack.addWidget(page)
        outer.addWidget(self.stack, 1)

    # ------------------------------------------------------------ helpers
    def retranslate(self) -> None:
        bold = QFont(self.font())
        bold.setBold(True)
        self.progress_lbl.setFont(bold)
        self.fact_title.setFont(bold)
        self.fact_title.setText("💡 " + tr("ln_fact_title"))
        self.fact_btn.setText(tr("ln_fact_next"))
        self.start_next.setText(tr("ln_next"))
        self._show_fact()
        self._load_guide()
        for page in self.pages[1:]:
            page.retranslate()
        self._refresh_list()

    def _load_guide(self) -> None:
        for lang in (T.lang, "en"):
            try:
                with open(resource("guide", f"{lang}.html"), "r", encoding="utf-8") as f:
                    self.guide_browser.setHtml(f.read())
                return
            except OSError:
                continue

    def _refresh_list(self) -> None:
        read = set(self.settings.get("learn_read", []))
        quiz = set(self.settings.get("quiz_ok", []))
        row = self.chapter_list.currentRow()
        self.chapter_list.blockSignals(True)
        self.chapter_list.clear()
        for i, (chid, *_rest) in enumerate(CHAPTERS):
            title = LC.chapter(chid)["t"]
            marks = (" ✓" if chid in read else "") + (" ★" if chid in quiz else "")
            self.chapter_list.addItem(f"{'▶' if i == 0 else f'{i}.'} {title}{marks}")
        self.chapter_list.setCurrentRow(max(0, row))
        self.chapter_list.blockSignals(False)
        total = len(CHAPTERS) + (len(CHAPTERS) - 1)
        done = len(read & {c[0] for c in CHAPTERS}) + len(quiz & {c[0] for c in CHAPTERS[1:]})
        self.progress.setRange(0, total)
        self.progress.setValue(done)
        self.progress_lbl.setText(tr("ln_progress", done=done, total=total))

    def _on_row(self, row: int) -> None:
        if row >= 0:
            self.stack.setCurrentIndex(row)

    def show_chapter(self, index: int) -> None:
        index = max(0, min(index, len(CHAPTERS) - 1))
        self.chapter_list.setCurrentRow(index)
        self.stack.setCurrentIndex(index)
        page = self.stack.currentWidget()
        if isinstance(page, ChapterPage):
            page.verticalScrollBar().setValue(0)

    def open_concept(self, cid: str) -> None:
        idx = chapter_of(cid)
        if idx is None:
            return
        self.show_chapter(idx)
        page = self.pages[idx]
        page.scroll_to(cid)

    def mark_read(self, chid: str) -> None:
        read = list(self.settings.get("learn_read", []))
        if chid not in read:
            read.append(chid)
            self.settings["learn_read"] = read
            self.settings.save()
        for page in self.pages[1:]:
            page.update_read()
        self._refresh_list()

    def mark_quiz(self, chid: str) -> None:
        ok = list(self.settings.get("quiz_ok", []))
        if chid not in ok:
            ok.append(chid)
            self.settings["quiz_ok"] = ok
            self.settings.save()
        self.mark_read(chid)

    def _show_fact(self) -> None:
        facts = LC.facts()
        self.fact_lbl.setText(facts[self._fact % len(facts)] if facts else "")

    def next_fact(self) -> None:
        self._fact += 1
        self._show_fact()

    def random_fact(self) -> str:
        facts = LC.facts()
        return random.choice(facts) if facts else ""
