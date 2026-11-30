"""Uniform scaling for the control panel.

The panel is a dense hardware-style layout, so instead of letting Qt squash
or clip controls when the window gets small, the whole panel is laid out at
(at least) its natural design size and scaled to fit the window, like
zooming a picture of a synth. Fonts, knobs and sliders stay in proportion at
any window size; spare room in one direction is given to the layout so the
panel always fills the window edge to edge.
"""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QFrame, QGraphicsScene, QGraphicsView, QWidget

MIN_SCALE = 0.35
MAX_SCALE = 3.0


class ScaledView(QGraphicsView):
    def __init__(self, content: QWidget, design: QSize | None = None, parent=None):
        super().__init__(parent)
        self.content = content
        self._scene = QGraphicsScene(self)
        self.proxy = self._scene.addWidget(content)
        self.setScene(self._scene)
        self.design = design or content.minimumSizeHint()
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        self.setViewportUpdateMode(QGraphicsView.SmartViewportUpdate)
        self.setMinimumSize(320, 220)
        self.scale_factor = 1.0

    def sizeHint(self) -> QSize:
        return self.design

    def fit(self):
        vw, vh = max(self.viewport().width(), 1), max(self.viewport().height(), 1)
        dw, dh = max(self.design.width(), 1), max(self.design.height(), 1)
        s = min(max(min(vw / dw, vh / dh), MIN_SCALE), MAX_SCALE)
        self.scale_factor = s
        # Lay the panel out at window/scale so it fills the window exactly.
        self.proxy.resize(vw / s, vh / s)
        self.resetTransform()
        self.scale(s, s)
        self._scene.setSceneRect(QRectF(0, 0, vw / s, vh / s))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.fit()

    def showEvent(self, e):
        super().showEvent(e)
        self.fit()
