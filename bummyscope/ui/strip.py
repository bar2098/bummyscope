"""Top strip: the five slots of the current tab (patches, layers or parts).

There is no in-window preview: the output window is the monitor, like the
original. The selected patch slot's thumbnail shows the live picture.
"""
from __future__ import annotations

import cv2
import numpy as np
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QWidget

from .widgets import ACCENT_HI, BORDER_HI, PANEL_BOT, PANEL_TOP


class Thumb(QWidget):
    clicked = Signal(int)

    def __init__(self, index: int, parent=None):
        super().__init__(parent)
        self.index = index
        self.selected = False
        self.off = False          # dimmed with "OFF" (an offline source layer)
        self.image: QImage | None = None
        self.setFixedSize(176, 150)
        self.setCursor(Qt.PointingHandCursor)
        self._rng = np.random.default_rng(index)

    def set_frame(self, frame: np.ndarray | None):
        if frame is None:
            # TV static: what an empty input looks like on a real mixer.
            n = (self._rng.random((36, 36)) * 255).astype(np.uint8)
            rgb = np.ascontiguousarray(np.repeat(n[:, :, None], 3, axis=2))
        else:
            small = cv2.resize(frame, (160, 120), interpolation=cv2.INTER_AREA)
            rgb = np.ascontiguousarray(cv2.cvtColor(small, cv2.COLOR_BGR2RGB))
        h, w = rgb.shape[:2]
        self.image = QImage(rgb.data, w, h, w * 3, QImage.Format_RGB888).copy()
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        p.setPen(QPen(ACCENT_HI if self.selected else BORDER_HI, 4 if self.selected else 2))
        p.setBrush(Qt.black)
        p.drawRoundedRect(r, 4, 4)
        if self.image is not None:
            inner = r.adjusted(6, 6, -6, -6)
            p.drawImage(inner, self.image)
        if self.off:
            p.fillRect(r.adjusted(6, 6, -6, -6), QColor(0, 0, 0, 170))
            p.setPen(QColor("#ece3da"))
            f = p.font()
            f.setBold(True)
            f.setPixelSize(22)
            p.setFont(f)
            p.drawText(r, Qt.AlignCenter, "OFF")
        p.setPen(Qt.white)
        f = p.font()
        f.setPixelSize(13)
        p.setFont(f)
        p.drawText(r.adjusted(8, 4, 0, 0), Qt.AlignLeft | Qt.AlignTop, str(self.index + 1))

    def mousePressEvent(self, e):
        self.clicked.emit(self.index)


class ScreenStrip(QWidget):
    layer_clicked = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(14)
        lay.addStretch(1)
        self.thumbs = []
        for i in range(5):
            t = Thumb(i)
            t.clicked.connect(self.layer_clicked)
            lay.addWidget(t, 0, Qt.AlignVCenter)
            self.thumbs.append(t)
        lay.addStretch(1)

    def select(self, n):
        for t in self.thumbs:
            t.selected = t.index == n
            t.update()

    def paintEvent(self, e):
        from PySide6.QtGui import QLinearGradient
        p = QPainter(self)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        g = QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0, PANEL_BOT)
        g.setColorAt(1, PANEL_BOT)
        p.setBrush(g)
        p.setPen(QPen(BORDER_HI, 1))
        p.drawRoundedRect(r, 4, 4)
