"""Synthesizer tab: master/fade/base color, and the 3-oscillator bank."""
from __future__ import annotations

from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from ..params import NUM_OSC
from .widgets import Knob, Panel, Radio, Slider


def build_synth_header(hub) -> QWidget:
    """Top-left block: Master | Fade + Rate | BH BS BV | color space."""
    w = Panel()
    g = QGridLayout()
    g.setSpacing(3)
    w.body.addLayout(g)
    g.addWidget(Slider(hub, "synth.master", vertical=True), 0, 0, 3, 1)
    g.addWidget(Radio(hub, "synth.fade", tall_boxes=True, row_h=34), 0, 1)
    g.addWidget(Slider(hub, "synth.rate", vertical=True), 0, 2)
    base = QHBoxLayout()
    base.setSpacing(2)
    w.base_sliders = [Slider(hub, f"synth.b{c}", vertical=True) for c in "hsv"]
    for s in w.base_sliders:
        base.addWidget(s)
    g.addLayout(base, 1, 1, 1, 2)
    g.addWidget(Radio(hub, "synth.color", horizontal=True, title=False, row_h=18), 2, 1, 1, 2)
    g.setRowStretch(0, 3)
    g.setRowStretch(1, 3)
    w.setFixedWidth(290)
    return w


class OscColumn(Panel):
    def __init__(self, hub, i: int):
        super().__init__(str(i))
        o = f"osc{i}."
        top = QHBoxLayout()
        top.addWidget(Knob(hub, o + "xfreq", size=80))
        top.addWidget(Radio(hub, o + "range", title=False, row_h=26))
        top.addWidget(Knob(hub, o + "yfreq", size=80))
        self.body.addLayout(top)

        knobs = QHBoxLayout()
        knobs.setSpacing(2)
        for k in ("xvol", "xphase"):
            knobs.addWidget(Knob(hub, o + k, size=48))
        knobs.addWidget(Knob(hub, o + "fm", size=30))
        for k in ("yvol", "yphase"):
            knobs.addWidget(Knob(hub, o + k, size=48))
        self.body.addLayout(knobs)
        self.body.addWidget(Radio(hub, o + "combine", horizontal=True, title=False, row_h=18))

        waves = QHBoxLayout()
        waves.addWidget(Radio(hub, o + "xwave", row_h=21))
        waves.addWidget(Radio(hub, o + "ywave", row_h=21))
        self.body.addLayout(waves)

        bottom = QHBoxLayout()
        bottom.setSpacing(3)
        bottom.addWidget(Slider(hub, o + "xsync", vertical=True), 1)
        hsv = QVBoxLayout()
        hsv.setSpacing(3)
        self.route = [Slider(hub, o + c) for c in "hsv"]
        for s in self.route:
            s.setMaximumHeight(52)
            hsv.addWidget(s)
        bottom.addLayout(hsv, 3)
        bottom.addWidget(Slider(hub, o + "ysync", vertical=True), 1)
        self.body.addLayout(bottom)


class SynthTab(QWidget):
    def __init__(self, hub, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.columns = [OscColumn(hub, i) for i in range(1, NUM_OSC + 1)]
        for c in self.columns:
            lay.addWidget(c)
