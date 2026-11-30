"""Custom-painted controls in the Bummyscope look.

Every control is bound to a param id.  `Hub` routes ParamState changes to the
widgets showing that param, and provides MIDI-learn via right-click.
"""
from __future__ import annotations

import math
import sys

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (QBrush, QColor, QFont, QLinearGradient, QPainter, QPen,
                           QRadialGradient)
from PySide6.QtWidgets import QFrame, QLabel, QMenu, QSizePolicy, QVBoxLayout, QWidget

from ..params import REGISTRY

# ---------------------------------------------------------------- theme
BG = QColor("#121110")
PANEL_TOP = QColor("#262220")
PANEL_BOT = QColor("#171514")
BOX = QColor("#141312")
BORDER = QColor("#36302b")
BORDER_HI = QColor("#4d443c")
ACCENT = QColor("#e8730c")
ACCENT_HI = QColor("#ff9a3c")
ACCENT_DK = QColor("#8a3f05")
TEXT = QColor("#f0ebe6")
TEXT_DIM = QColor("#a39a91")
ACCENT_GLOW = QColor("#ffc078")   # top of the orange gradient
ACCENT_GRAD_CSS = "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ffc078, stop:0.45 #f07a12, stop:1 #9a4206)"


def orange_gradient(top, bottom, bright=False) -> QLinearGradient:
    """Amber -> orange -> burnt orange, used by every accent so they match."""
    g = QLinearGradient(top, bottom)
    g.setColorAt(0, ACCENT_GLOW if not bright else QColor("#ffd9a8"))
    g.setColorAt(0.45, ACCENT_HI if bright else ACCENT)
    g.setColorAt(1, ACCENT_DK)
    return g


LEARN = QColor("#4ec9f2")

FONT_FAMILY = "Futura" if sys.platform == "darwin" else "DejaVu Sans"


def font(size=11, bold=False) -> QFont:
    f = QFont(FONT_FAMILY)
    f.setPixelSize(size)
    f.setBold(bold)
    return f


STYLESHEET = f"""
QWidget {{ background: transparent; color: {TEXT.name()}; font-family: "{FONT_FAMILY}"; font-size: 12px; }}
QMainWindow, QDialog {{ background: {BG.name()}; }}
QPushButton {{ background: qlineargradient(y1:0, y2:1, stop:0 #302a26, stop:1 #1e1b19);
  border: 1px solid {BORDER_HI.name()}; border-radius: 4px; padding: 4px 10px; font-weight: bold; }}
QPushButton:hover {{ border-color: {ACCENT_HI.name()}; }}
QPushButton:pressed, QPushButton:checked {{ background: {ACCENT_GRAD_CSS}; color: #1a1008; }}
QComboBox, QListWidget, QTableWidget, QSpinBox, QLineEdit {{ background: {BOX.name()};
  border: 1px solid {BORDER.name()}; border-radius: 3px; padding: 3px; }}
QComboBox QAbstractItemView {{ background: {BOX.name()}; selection-background-color: {ACCENT_DK.name()}; }}
QHeaderView::section {{ background: #1e1b19; border: 0; padding: 3px; }}
QTableWidget::item:selected, QListWidget::item:selected {{ background: {ACCENT_GRAD_CSS}; color: #1a1008; }}
QMenu {{ background: #221e1b; border: 1px solid {BORDER_HI.name()}; }}
QMenu::item:selected {{ background: {ACCENT_GRAD_CSS}; color: #1a1008; }}
QGroupBox {{ border: 1px solid {BORDER.name()}; border-radius: 4px; margin-top: 14px; padding-top: 6px; font-weight: bold; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 8px; }}
QToolTip {{ background: #221e1b; color: {TEXT.name()}; border: 1px solid {BORDER_HI.name()}; }}
"""


class Hub:
    """Connects ParamState <-> widgets <-> MIDI mapper."""

    def __init__(self, state, mapper=None, arms=None):
        self.state = state
        self.mapper = mapper
        self.arms = arms  # audio.AudioArms (param id -> "l"/"r")
        self.widgets: dict[str, list[QWidget]] = {}
        state.listen(self._changed)
        if mapper is not None:
            mapper.on_change.append(self._midi_changed)

    def register(self, w, pid):
        self.widgets.setdefault(pid, []).append(w)

    def unregister(self, w, pid):
        lst = self.widgets.get(pid, [])
        if w in lst:
            lst.remove(w)

    def _changed(self, pid, value):
        for w in self.widgets.get(pid, ()):
            w.on_value(value)

    def _midi_changed(self):
        for lst in self.widgets.values():
            for w in lst:
                w.update()

    def is_learning(self, pid):
        return self.mapper is not None and self.mapper.learning == pid

    def is_mapped(self, pid):
        return self.mapper is not None and bool(self.mapper.keys_for(pid))

    def badge(self, pid) -> str:
        """Corner label: CC/note number when MIDI-locked, L/R when armed to audio."""
        parts = []
        if self.mapper is not None:
            for k in self.mapper.keys_for(pid):
                parts.append(str(k.number) if k.kind != "pitch" else "PB")
        if self.arms is not None and pid in self.arms.arms:
            parts.append(self.arms.arms[pid].upper())
        return " ".join(parts)

    def arm(self, pid, side):
        if side is None:
            self.arms.arms.pop(pid, None)
        else:
            self.arms.arms[pid] = side
        self._midi_changed()

    def context_menu(self, w, pid, pos, resettable=True):
        m = QMenu(w)
        if self.mapper is not None:
            if self.is_learning(pid):
                m.addAction("Cancel Learn", lambda: self.mapper.learn(None))
            else:
                m.addAction("Learn MIDI", lambda: self.mapper.learn(pid))
            for k in self.mapper.keys_for(pid):
                m.addAction(f"Forget MIDI ({k.label()})", lambda: self.mapper.unmap(pid))
        if self.arms is not None and pid in REGISTRY:
            m.addSeparator()
            m.addAction("Arm to Audio L", lambda: self.arm(pid, "l"))
            m.addAction("Arm to Audio R", lambda: self.arm(pid, "r"))
            if pid in self.arms.arms:
                m.addAction("Disarm Audio", lambda: self.arm(pid, None))
        if resettable and pid in REGISTRY:
            m.addSeparator()
            m.addAction("Reset to default", lambda: self.state.set(pid, REGISTRY[pid].default))
        from PySide6.QtGui import QCursor
        m.exec(QCursor.pos())  # mapToGlobal is unaware of the panel's scaling


class Bound(QWidget):
    """Base for a control bound to a param id (re-targetable for per-layer pages)."""

    def __init__(self, hub: Hub, pid: str, label: str | None = None, parent=None):
        super().__init__(parent)
        self.hub = hub
        self.pid = pid
        self.param = REGISTRY[pid]
        self.label = self.param.label if label is None else label
        self.value = hub.state[pid]
        hub.register(self, pid)
        self.setToolTip(pid)

    def retarget(self, pid: str):
        self.hub.unregister(self, self.pid)
        self.pid = pid
        self.param = REGISTRY[pid]
        self.hub.register(self, pid)
        self.setToolTip(pid)
        self.on_value(self.hub.state[pid])

    def on_value(self, v):
        self.value = v
        self.update()

    def commit(self, v):
        self.hub.state.set(self.pid, v)

    @property
    def norm(self):
        return self.param.to_norm(self.value)

    def contextMenuEvent(self, e):
        self.hub.context_menu(self, self.pid, e.pos())

    def paint_frame(self, p: QPainter, title=True) -> QRectF:
        """Inset box with title like a hardware panel section. Returns content rect."""
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(LEARN if self.hub.is_learning(self.pid) else BORDER, 2 if self.hub.is_learning(self.pid) else 1))
        p.setBrush(BOX)
        p.drawRoundedRect(r, 3, 3)
        top = r.top() + 2
        learning = self.hub.is_learning(self.pid)
        if title and self.label:
            p.setPen(LEARN if learning else TEXT)
            p.setFont(font(12, True))
            p.drawText(QRectF(r.left(), r.top() + 2, r.width(), 16), Qt.AlignHCenter | Qt.AlignVCenter,
                       "Learn" if learning else self.label)
            top += 16
        badge = self.hub.badge(self.pid)
        if badge:
            p.setPen(ACCENT_HI)
            p.setFont(font(9, True))
            p.drawText(QRectF(r.left(), r.bottom() - 12, r.width() - 3, 11), Qt.AlignRight | Qt.AlignVCenter, badge)
        return QRectF(r.left() + 4, top, r.width() - 8, r.bottom() - top - 3)


# ---------------------------------------------------------------- Knob
class Knob(Bound):
    def __init__(self, hub, pid, label=None, size=60, parent=None):
        super().__init__(hub, pid, label, parent)
        self.setMinimumSize(size + 12, size + 26)
        self._drag = None

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = self.paint_frame(p)
        d = min(c.width(), c.height()) - 4
        center = c.center()
        g = QRadialGradient(center - QPointF(0, d * 0.15), d * 0.6)
        g.setColorAt(0, QColor("#2e1d10"))
        g.setColorAt(0.55, QColor("#0b0a09"))
        g.setColorAt(1, QColor("#000000"))
        p.setBrush(g)
        p.setPen(QPen(QColor("#3a332d"), 1.2))
        p.drawEllipse(center, d / 2, d / 2)
        # 0 at 7 o'clock, max at 5 o'clock (270° sweep)
        a = math.radians(225 - 270 * self.norm)
        tip = center + QPointF(math.cos(a), -math.sin(a)) * d * 0.46
        lg = QLinearGradient(center, tip)
        lg.setColorAt(0, ACCENT_DK)
        lg.setColorAt(1, ACCENT_GLOW)
        p.setPen(QPen(QBrush(lg), max(2.0, d / 22), Qt.SolidLine, Qt.RoundCap))
        p.drawLine(center, tip)
        if self.underMouse() or self._drag:
            p.setPen(TEXT_DIM)
            p.setFont(font(10))
            p.drawText(QRectF(c.left(), c.bottom() - 13, c.width(), 13), Qt.AlignCenter, _fmt(self.value))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = (e.position().y(), self.norm)

    def mouseMoveEvent(self, e):
        if self._drag:
            y0, n0 = self._drag
            k = 0.0015 if e.modifiers() & Qt.ShiftModifier else 0.006
            self.commit(self.param.from_norm(n0 + (y0 - e.position().y()) * k))

    def mouseReleaseEvent(self, e):
        self._drag = None
        self.update()

    def mouseDoubleClickEvent(self, e):
        self.commit(self.param.default)

    def wheelEvent(self, e):
        step = 1 if self.param.kind != "float" else 0.01
        d = e.angleDelta().y() / 120
        if self.param.kind == "float":
            self.commit(self.param.from_norm(self.norm + d * step))
        else:
            self.commit(self.value + d)

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()


# ---------------------------------------------------------------- Slider
class Slider(Bound):
    def __init__(self, hub, pid, label=None, vertical=False, title=True, parent=None):
        super().__init__(hub, pid, label, parent)
        self.vertical = vertical
        self.title = title
        self._dragging = False
        if vertical:
            self.setMinimumSize(44, 90)
            self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        else:
            self.setMinimumSize(90, 44 if title else 26)
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

    def _track(self, c: QRectF):
        if self.vertical:
            return QRectF(c.center().x(), c.top() + 8, 0, c.height() - 16)
        return QRectF(c.left() + 10, c.center().y() + 2, c.width() - 20, 0)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = self.paint_frame(p, self.title)
        self._content = c
        t = self._track(c)
        p.setPen(QPen(QColor("#4a423a"), 2))
        p.drawLine(t.topLeft(), t.bottomRight())
        n = self.norm
        if self.vertical:
            hw, hh = min(c.width() - 8, 46), 14
            pos = QPointF(t.left(), t.bottom() - n * t.height())
        else:
            hw, hh = 22, min(c.height() - 4, 22)
            pos = QPointF(t.left() + n * t.width(), t.top())
        r = QRectF(pos.x() - hw / 2, pos.y() - hh / 2, hw, hh)
        p.setBrush(orange_gradient(r.topLeft(), r.bottomLeft(), bright=self._dragging))
        p.setPen(QPen(QColor("#7a5a40"), 1))
        p.drawRoundedRect(r, 2, 2)
        if self.underMouse() or self._dragging:
            p.setPen(TEXT_DIM)
            p.setFont(font(10))
            if self.vertical:
                p.drawText(QRectF(c.left(), c.bottom() - 12, c.width(), 12), Qt.AlignCenter, _fmt(self.value))
            else:
                p.drawText(QRectF(c.right() - 44, c.top() - (16 if self.title else 0), 44, 14), Qt.AlignRight, _fmt(self.value))

    def _set_from(self, pos):
        t = self._track(getattr(self, "_content", QRectF(self.rect())))
        if self.vertical:
            n = (t.bottom() - pos.y()) / max(t.height(), 1)
        else:
            n = (pos.x() - t.left()) / max(t.width(), 1)
        self.commit(self.param.from_norm(n))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._dragging = True
            self._set_from(e.position())

    def mouseMoveEvent(self, e):
        if self._dragging:
            self._set_from(e.position())

    def mouseReleaseEvent(self, e):
        self._dragging = False
        self.update()

    def mouseDoubleClickEvent(self, e):
        self.commit(self.param.default)

    def wheelEvent(self, e):
        self.commit(self.param.from_norm(self.norm + e.angleDelta().y() / 120 * 0.01))

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()


# ---------------------------------------------------------------- RadioGroup
class Radio(Bound):
    """Column (or row) of square toggles, one per choice."""

    def __init__(self, hub, pid, label=None, labels=None, horizontal=False, row_h=22,
                 title=True, tall_boxes=False, columns=1, parent=None):
        super().__init__(hub, pid, label, parent)
        self.labels = labels or self.param.choices
        self.horizontal = horizontal
        self.columns = columns
        self.row_h = row_h
        self.title = title and bool(self.label)
        self.tall = tall_boxes
        n = len(self.labels)
        head = 18 if self.title else 2
        if horizontal:
            self.setMinimumSize(62 * n, head + row_h + 6)
        else:
            rows = -(-n // columns)
            self.setMinimumSize(86 * columns, head + rows * row_h + 6)

    def _rows(self, c: QRectF):
        n = len(self.labels)
        if self.columns > 1:
            rows = -(-n // self.columns)
            w, h = c.width() / self.columns, c.height() / rows
            return [QRectF(c.left() + (i // rows) * w, c.top() + (i % rows) * h, w, h) for i in range(n)]
        if self.horizontal:
            w = c.width() / n
            return [QRectF(c.left() + i * w, c.top(), w, c.height()) for i in range(n)]
        h = c.height() / n
        return [QRectF(c.left(), c.top() + i * h, c.width(), h) for i in range(n)]

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = self.paint_frame(p, self.title)
        self._content = c
        for i, (r, text) in enumerate(zip(self._rows(c), self.labels)):
            bh = min(r.height() - 6, 34 if self.tall else 14)
            bw = 12 if self.tall else (16 if self.columns > 1 else 22)
            box = QRectF(r.left() + 6, r.center().y() - bh / 2, bw, bh)
            on = i == int(self.value)
            if on:
                p.setBrush(orange_gradient(box.topLeft(), box.bottomLeft()))
            else:
                p.setBrush(QColor("#0e0d0c"))
            p.setPen(QPen(QColor("#6a6058") if not on else QColor("#ffb066"), 1.2))
            p.drawRoundedRect(box, 3, 3)
            p.setPen(TEXT if on else TEXT_DIM)
            p.setFont(font(11 if self.columns > 1 or self.row_h < 20 else 12))
            p.drawText(QRectF(box.right() + 6, r.top(), r.width() - bw - 14, r.height()),
                       Qt.AlignVCenter | Qt.AlignLeft, text)

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        for i, r in enumerate(self._rows(getattr(self, "_content", QRectF(self.rect())))):
            if r.contains(e.position()):
                self.commit(i)


# ---------------------------------------------------------------- NumberBox
class NumberBox(Bound):
    """'Label | value' cell; drag vertically or scroll to change."""

    def __init__(self, hub, pid, label=None, parent=None):
        super().__init__(hub, pid, label, parent)
        self.setMinimumSize(120, 36)
        self._drag = None

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(LEARN if self.hub.is_learning(self.pid) else BORDER, 1))
        p.setBrush(BOX)
        p.drawRoundedRect(r, 3, 3)
        split = r.left() + r.width() * 0.55
        p.drawLine(QPointF(split, r.top()), QPointF(split, r.bottom()))
        p.setPen(TEXT)
        p.setFont(font(13, True))
        p.drawText(QRectF(r.left() + 8, r.top(), split - r.left() - 8, r.height()), Qt.AlignVCenter, self.label)
        p.drawText(QRectF(split, r.top(), r.right() - split - 8, r.height()), Qt.AlignVCenter | Qt.AlignRight,
                   _fmt(self.value))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = (e.position().y(), self.value)

    def mouseMoveEvent(self, e):
        if self._drag:
            y0, v0 = self._drag
            self.commit(v0 + (y0 - e.position().y()) / 4)

    def mouseReleaseEvent(self, e):
        self._drag = None

    def wheelEvent(self, e):
        self.commit(self.value + (1 if e.angleDelta().y() > 0 else -1))


# ---------------------------------------------------------------- Panel
class Panel(QFrame):
    """Titled section with the dark purple gradient."""

    def __init__(self, title="", parent=None):
        super().__init__(parent)
        self.title = title
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(6, 28 if title else 6, 6, 6)
        self.body.setSpacing(4)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        g = QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0, PANEL_TOP)
        g.setColorAt(1, PANEL_BOT)
        p.setBrush(g)
        p.setPen(QPen(BORDER_HI, 1.2))
        p.drawRoundedRect(r, 4, 4)
        if self.title:
            p.setPen(TEXT)
            p.setFont(font(17, True))
            p.drawText(QRectF(r.left(), r.top() + 3, r.width(), 24), Qt.AlignCenter, self.title)


class Caption(QLabel):
    def __init__(self, text, size=12, bold=True):
        super().__init__(text)
        self.setFont(font(size, bold))
        self.setAlignment(Qt.AlignCenter)


class TabBar(QWidget):
    """Big bottom tab buttons."""
    changed = Signal(int)

    def __init__(self, names, parent=None):
        super().__init__(parent)
        self.names = names
        self.index = 0
        self.setMinimumHeight(46)

    def set_index(self, i):
        self.index = i
        self.update()
        self.changed.emit(i)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        n = len(self.names)
        w = self.width() / n
        for i, name in enumerate(self.names):
            r = QRectF(i * w + 1, 1, w - 2, self.height() - 2)
            g = QLinearGradient(r.topLeft(), r.bottomLeft())
            if i == self.index:
                g = orange_gradient(r.topLeft(), r.bottomLeft())
            else:
                g.setColorAt(0, QColor("#2a2522"))
                g.setColorAt(1, QColor("#1e1b19"))
            p.setBrush(g)
            p.setPen(QPen(BORDER_HI, 1))
            p.drawRoundedRect(r, 5, 5)
            p.setPen(QColor("#1a1008") if i == self.index else TEXT)  # dark text on the orange tab
            p.setFont(font(19, True))
            p.drawText(r, Qt.AlignCenter, name)

    def mousePressEvent(self, e):
        self.set_index(int(e.position().x() / (self.width() / len(self.names))))


def _fmt(v):
    if isinstance(v, int):
        return str(v)
    return f"{v:.2f}" if abs(v) < 10 else f"{v:.1f}"
