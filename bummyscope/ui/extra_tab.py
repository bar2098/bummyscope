"""Extra tab: Starfield, Scanlines, Distortion, Pixel Mask, Output, Audio, OpenGL Settings."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from .widgets import ACCENT_HI, BORDER, Knob, NumberBox, Panel, Radio, Slider


class Meter(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.level = 0.0
        self.setFixedWidth(26)

    def set_level(self, v):
        self.level = float(min(max(v, 0), 1))
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.fillRect(r, Qt.black)
        h = r.height() * self.level
        p.fillRect(QRectF(r.left() + 3, r.bottom() - h, r.width() - 6, h), ACCENT_HI)


class Scope(QWidget):
    """Tiny oscilloscope / spectrum view of the audio input."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.data = np.zeros(128)
        self.setMinimumHeight(40)

    def set_data(self, d):
        self.data = np.asarray(d, float)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.fillRect(r, Qt.black)
        p.setPen(QPen(BORDER, 1))
        p.drawRect(r)
        d = self.data
        if len(d) < 2:
            return
        pts = [QPointF(r.left() + i / (len(d) - 1) * r.width(), r.center().y() - float(np.clip(y, -1, 1)) * r.height() / 2)
               for i, y in enumerate(d)]
        p.setPen(QPen(ACCENT_HI, 1.4))
        p.drawPolyline(QPolygonF(pts))


class ExtraTab(QWidget):
    def __init__(self, hub, parent=None):
        super().__init__(parent)
        self.hub = hub
        g = QGridLayout(self)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(6)
        g.addWidget(self._starfield(), 0, 0, 1, 2)
        g.addWidget(self._scanlines(), 0, 2)
        g.addWidget(self._distortion(), 1, 0, 1, 2)
        g.addWidget(self._pixel_mask(), 1, 2)
        g.addWidget(self._output(), 2, 0)
        g.addWidget(self._audio(), 2, 1)
        g.addWidget(self._opengl(), 2, 2)
        g.setColumnStretch(0, 2)
        g.setColumnStretch(1, 4)
        g.setColumnStretch(2, 6)

    def _starfield(self):
        hub = self.hub
        p = Panel("Starfield")
        top = QHBoxLayout()
        top.setSpacing(3)
        top.addWidget(Radio(hub, "sf.mode", row_h=20))
        for c in "hsv":
            top.addWidget(Slider(hub, f"sf.{c}", vertical=True))
        top.addWidget(Radio(hub, "sf.blend", row_h=19, columns=2), 2)
        top.addWidget(Slider(hub, "sf.vol", vertical=True))
        sort = QVBoxLayout()
        sort.addWidget(Radio(hub, "sf.sort", tall_boxes=True, row_h=34))
        sort.addWidget(NumberBox(hub, "sf.pos"))
        top.addLayout(sort)
        p.body.addLayout(top, 1)
        bot = QHBoxLayout()
        for k in ("speed", "amount", "depth"):
            bot.addWidget(Slider(hub, f"sf.{k}"))
        p.body.addLayout(bot)
        return p

    def _scanlines(self):
        hub = self.hub
        p = Panel("Scanlines")
        top = QHBoxLayout()
        top.setSpacing(3)
        left = QVBoxLayout()
        left.addWidget(Radio(hub, "sl.mode", row_h=20))
        left.addWidget(NumberBox(hub, "sl.pos"))
        top.addLayout(left)
        for c in ("ah", "as", "av", "bh", "bs", "bv"):
            top.addWidget(Slider(hub, f"sl.{c}", vertical=True))
        knobs = QGridLayout()
        knobs.setSpacing(2)
        for i, k in enumerate(("area", "freq", "center", "phase")):
            knobs.addWidget(Knob(hub, f"sl.{k}", size=34), i // 2, i % 2)
        top.addLayout(knobs)
        top.addWidget(Radio(hub, "sl.bwave", row_h=19), 1)
        top.addWidget(Radio(hub, "sl.blend", row_h=19, columns=2), 2)
        p.body.addLayout(top, 1)
        bot = QHBoxLayout()
        bot.addWidget(Slider(hub, "sl.vol"))
        bot.addWidget(NumberBox(hub, "sl.amount"))
        bot.addWidget(NumberBox(hub, "sl.size"))
        for k in ("jitter", "bend", "scroll"):
            bot.addWidget(Slider(hub, f"sl.{k}"))
        p.body.addLayout(bot)
        return p

    def _distortion(self):
        hub = self.hub
        p = Panel("Distortion")
        top = QHBoxLayout()
        top.addWidget(Radio(hub, "dist.mode", row_h=21))
        top.addWidget(Knob(hub, "dist.amount", size=120), 1)
        top.addWidget(Knob(hub, "dist.radius", size=120), 1)
        p.body.addLayout(top, 1)
        bot = QHBoxLayout()
        for k in ("hbend", "vbend", "speed"):
            bot.addWidget(Slider(hub, f"dist.{k}"))
        p.body.addLayout(bot)
        return p

    def _pixel_mask(self):
        hub = self.hub
        p = Panel("Pixel Mask")
        top = QHBoxLayout()
        top.setSpacing(3)
        top.addWidget(Radio(hub, "pm.mode", row_h=26), 2)
        for c in "abc":
            for ch in "rgb":
                top.addWidget(Slider(hub, f"pm.{c}{ch}", vertical=True))
        top.addWidget(Slider(hub, "pm.vol", vertical=True))
        p.body.addLayout(top, 1)
        bot = QHBoxLayout()
        bot.addWidget(NumberBox(hub, "pm.offset", "Offset"))
        bot.addWidget(NumberBox(hub, "pm.size", "Size"))
        bot.addWidget(Slider(hub, "pm.degrade"), 2)
        p.body.addLayout(bot)
        return p

    def _output(self):
        p = Panel("Output")
        self.out_btn = QPushButton("Output Window")
        self.out_btn.setCheckable(True)
        self.full_btn = QPushButton("Fullscreen")
        self.rec_btn = QPushButton("Record")
        self.rec_btn.setCheckable(True)
        self.snap_btn = QPushButton("Snapshot")
        for b in (self.out_btn, self.full_btn, self.rec_btn, self.snap_btn):
            b.setMinimumHeight(34)
            p.body.addWidget(b)
        p.body.addStretch(1)
        return p

    def _audio(self):
        hub = self.hub
        p = Panel("Audio")
        row = QHBoxLayout()
        row.setSpacing(3)
        self.meters = [Meter(), Meter()]
        for i, side in enumerate("lr"):
            col = QVBoxLayout()
            col.addWidget(Radio(hub, f"audio.{side}_mode", side.upper(), row_h=20))
            sl = QHBoxLayout()
            sl.setSpacing(2)
            for k in ("gain", "base", "change"):
                sl.addWidget(Slider(hub, f"audio.{side}_{k}", vertical=True))
            col.addLayout(sl, 1)
            if i == 0:
                row.addWidget(self.meters[0])
                row.addLayout(col, 1)
            else:
                row.addLayout(col, 1)
                row.addWidget(self.meters[1])
        p.body.addLayout(row, 1)
        self.scope = Scope()
        self.scope_mode = QPushButton("Signal")
        self.scope_mode.setCheckable(True)
        self.scope_mode.toggled.connect(lambda on: self.scope_mode.setText("Spectrum" if on else "Signal"))
        sb = QHBoxLayout()
        sb.addWidget(self.scope, 3)
        sb.addWidget(self.scope_mode, 1)
        p.body.addLayout(sb)
        return p

    def _opengl(self):
        hub = self.hub
        p = Panel("OpenGL Settings")
        g = QGridLayout()
        g.setSpacing(3)
        g.addWidget(Slider(hub, "gl.update_rate"), 0, 0, 1, 2)
        g.addWidget(Slider(hub, "gl.feedback"), 0, 2, 1, 2)
        g.addWidget(Radio(hub, "gl.renderer", row_h=24), 0, 4, 2, 1)
        g.addWidget(Slider(hub, "gl.pixel_size"), 1, 0, 1, 4)
        g.addWidget(Slider(hub, "gl.barrel"), 2, 0, 1, 2)
        g.addWidget(Slider(hub, "gl.blur"), 2, 2, 1, 2)
        g.addWidget(Slider(hub, "gl.rotation"), 2, 4)
        g.addWidget(Radio(hub, "gl.aa", tall_boxes=False, row_h=20), 3, 0, 2, 1)
        g.addWidget(Slider(hub, "gl.xdir"), 3, 1)
        g.addWidget(Slider(hub, "gl.ydir"), 3, 2)
        g.addWidget(Slider(hub, "gl.fb_hue"), 3, 3)
        g.addWidget(Slider(hub, "gl.zoom"), 3, 4)
        g.addWidget(Radio(hub, "gl.fb_mode", horizontal=True, title=False, row_h=18), 4, 1, 1, 2)
        g.addWidget(Slider(hub, "gl.glow"), 4, 3)
        g.addWidget(Slider(hub, "gl.vignette"), 4, 4)
        p.body.addLayout(g)
        return p

    def refresh(self, audio):
        self.meters[0].set_level(audio.level[0] * 4)
        self.meters[1].set_level(audio.level[1] * 4)
        if self.scope_mode.isChecked():
            s = audio.spectrum[:, 0]
            self.scope.set_data(s / max(s.max(), 1e-6) * 2 - 1)
        else:
            self.scope.set_data(audio.scope[:, 0] * 4)
