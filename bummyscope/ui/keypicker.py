"""Key color picker: swatch + eyedropper under the Alpha (key) sliders.

* Swatch    - shows the current key color; click for a color dialog.
* Eyedropper - opens the layer's current video frame; click the color to key out.
Both set the layer's key H/S/V and switch keying on (Chroma) if it was off.
"""
from __future__ import annotations

import colorsys

import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QColorDialog, QDialog, QLabel, QVBoxLayout, QWidget

from .widgets import ACCENT_HI, BORDER, BOX, LEARN, TEXT, TEXT_DIM, Bound, font

PICK_RADIUS = 2   # average a (2r+1)^2 patch so video noise doesn't skew the key


def sample_color(frame_bgr: np.ndarray, x: int, y: int, r: int = PICK_RADIUS) -> tuple[int, int, int]:
    """Average RGB around (x, y) in a BGR frame."""
    h, w = frame_bgr.shape[:2]
    x0, x1 = max(0, x - r), min(w, x + r + 1)
    y0, y1 = max(0, y - r), min(h, y + r + 1)
    b, g, rr = frame_bgr[y0:y1, x0:x1].reshape(-1, 3).mean(axis=0)
    return int(round(rr)), int(round(g)), int(round(b))


def apply_key_color(state, prefix: str, rgb: tuple[int, int, int]):
    """Set key H/S/V from an RGB color and make sure keying is on."""
    h, s, v = colorsys.rgb_to_hsv(*(c / 255.0 for c in rgb))
    state.update({prefix + "key_h": h, prefix + "key_s": s, prefix + "key_v": v})
    if state[prefix + "key_mode"] == 0:
        state.set(prefix + "key_mode", 2)  # Chroma


def paint_eyedropper(p: QPainter, r: QRectF, color: QColor):
    """A small pipette drawn with paths (no icon font / emoji needed)."""
    p.save()
    p.translate(r.center())
    s = min(r.width(), r.height()) / 20.0
    p.scale(s, s)
    p.rotate(45)
    pen = QPen(color, 1.6)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    body = QPainterPath()
    body.addRoundedRect(QRectF(-2.2, -6, 4.4, 9), 1.2, 1.2)      # glass tube
    p.drawPath(body)
    p.setBrush(color)
    p.drawRoundedRect(QRectF(-3.4, -9.5, 6.8, 3.8), 1.4, 1.4)    # rubber bulb
    p.setBrush(Qt.NoBrush)
    tip = QPainterPath()
    tip.moveTo(-1.2, 3)
    tip.lineTo(0, 8)
    tip.lineTo(1.2, 3)
    p.drawPath(tip)
    p.restore()


class KeyColorWidget(Bound):
    """Bound to key_h (and listens to key_s / key_v) of the selected layer."""

    pick_requested = Signal()

    def __init__(self, hub, pid_h: str, parent=None):
        super().__init__(hub, pid_h, "Key Color", parent)
        self._extra = []
        self._hover = False
        self._register_extra()
        self.setMinimumSize(120, 46)
        self.setMouseTracking(True)
        self.setToolTip("Click the swatch for a color dialog, or the dropper to pick from the video")

    # follow key_s / key_v too
    def _register_extra(self):
        for pid in self._extra:
            self.hub.unregister(self, pid)
        prefix = self.pid.rsplit(".", 1)[0] + "."
        self._extra = [prefix + "key_s", prefix + "key_v"]
        for pid in self._extra:
            self.hub.register(self, pid)

    def retarget(self, pid: str):
        super().retarget(pid)
        self._register_extra()

    @property
    def prefix(self) -> str:
        return self.pid.rsplit(".", 1)[0] + "."

    def key_rgb(self) -> tuple[int, int, int]:
        st = self.hub.state
        r, g, b = colorsys.hsv_to_rgb(st[self.prefix + "key_h"], st[self.prefix + "key_s"], st[self.prefix + "key_v"])
        return int(r * 255), int(g * 255), int(b * 255)

    def _rects(self):
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        d = r.height() - 8
        dropper = QRectF(r.right() - d - 4, r.top() + 4, d, d)
        swatch = QRectF(r.left() + 6, r.top() + 4, dropper.left() - r.left() - 14, d)
        return r, swatch, dropper

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r, swatch, dropper = self._rects()
        p.setPen(QPen(BORDER, 1))
        p.setBrush(BOX)
        p.drawRoundedRect(r, 3, 3)
        on = self.hub.state[self.prefix + "key_mode"] != 0
        p.setPen(QPen(ACCENT_HI if on else TEXT_DIM, 1.5))
        p.setBrush(QColor(*self.key_rgb()))
        p.drawRoundedRect(swatch, 3, 3)
        p.setPen(TEXT if on else TEXT_DIM)
        p.setFont(font(10, True))
        p.drawText(swatch.adjusted(4, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft,
                   "" if swatch.width() < 60 else ("KEY" if on else "key off"))
        hover = self._hover
        p.setPen(QPen(LEARN if hover else BORDER, 1))
        p.setBrush(QColor("#221e1b"))
        p.drawRoundedRect(dropper, 4, 4)
        paint_eyedropper(p, dropper, LEARN if hover else TEXT)

    def mouseMoveEvent(self, e):
        hover = self._rects()[2].contains(e.position())
        if hover != self._hover:
            self._hover = hover
            self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        _, swatch, dropper = self._rects()
        if dropper.contains(e.position()):
            self.pick_requested.emit()
        elif swatch.contains(e.position()):
            c = QColorDialog.getColor(QColor(*self.key_rgb()), self, "Key color")
            if c.isValid():
                apply_key_color(self.hub.state, self.prefix, (c.red(), c.green(), c.blue()))


class FrameView(QWidget):
    """Shows a frame; reports clicks/hover in frame pixel coordinates."""

    picked = Signal(int, int)
    hovered = Signal(int, int)

    def __init__(self, frame_bgr: np.ndarray, parent=None):
        super().__init__(parent)
        self.frame = frame_bgr
        rgb = np.ascontiguousarray(cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB))
        h, w = rgb.shape[:2]
        self.image = QImage(rgb.data, w, h, w * 3, QImage.Format_RGB888).copy()
        self.setMouseTracking(True)
        self.setCursor(Qt.CrossCursor)
        s = min(900 / w, 600 / h, 1.0) if max(w, h) > 0 else 1.0
        self.setMinimumSize(int(w * s), int(h * s))

    def _target(self) -> QRectF:
        w, h = self.image.width(), self.image.height()
        s = min(self.width() / w, self.height() / h)
        return QRectF((self.width() - w * s) / 2, (self.height() - h * s) / 2, w * s, h * s)

    def to_frame(self, pos: QPointF):
        t = self._target()
        if not t.contains(pos):
            return None
        x = int((pos.x() - t.left()) / t.width() * self.image.width())
        y = int((pos.y() - t.top()) / t.height() * self.image.height())
        return min(x, self.image.width() - 1), min(y, self.image.height() - 1)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), Qt.black)
        p.drawImage(self._target(), self.image)

    def mouseMoveEvent(self, e):
        xy = self.to_frame(e.position())
        if xy:
            self.hovered.emit(*xy)

    def mousePressEvent(self, e):
        xy = self.to_frame(e.position())
        if xy and e.button() == Qt.LeftButton:
            self.picked.emit(*xy)


class PickKeyDialog(QDialog):
    """Click the color in the video that should become transparent."""

    def __init__(self, frame_bgr: np.ndarray, layer: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Pick key color - layer {layer}")
        self.frame = frame_bgr
        self.color: tuple[int, int, int] | None = None
        lay = QVBoxLayout(self)
        self.info = QLabel("Click the color to key out (Esc to cancel)")
        self.info.setFont(font(13, True))
        lay.addWidget(self.info)
        self.view = FrameView(frame_bgr)
        self.view.hovered.connect(self._hover)
        self.view.picked.connect(self._pick)
        lay.addWidget(self.view, 1)

    def _hover(self, x, y):
        r, g, b = sample_color(self.frame, x, y)
        self.info.setText(f"Click to key out  rgb({r}, {g}, {b})")
        self.info.setStyleSheet(f"border-left: 28px solid rgb({r},{g},{b}); padding-left: 8px;")

    def _pick(self, x, y):
        self.color = sample_color(self.frame, x, y)
        self.accept()
