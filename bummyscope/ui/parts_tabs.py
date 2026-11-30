"""Arabesque and Figure tabs. Each edits one of five parts, picked from the strip thumbnails."""
from __future__ import annotations

from PySide6.QtWidgets import (QFileDialog, QGridLayout, QHBoxLayout, QPushButton, QVBoxLayout,
                               QWidget)

from .bitmap_editor import BitmapEditor
from .widgets import Bound, Knob, NumberBox, Panel, Radio, Slider


class PartTab(QWidget):
    """Builds controls for part 1 and re-targets them (arN./figN.) on selection."""

    kind = ""

    def __init__(self, hub, parent=None):
        super().__init__(parent)
        self.hub = hub
        self.part = 0
        self.bound: list[Bound] = []

    def b(self, w):
        self.bound.append(w)
        return w

    def P(self, key: str) -> str:
        return f"{self.kind}1.{key}"

    def select_part(self, n: int):
        self.part = n
        for w in self.bound:
            w.retarget(f"{self.kind}{n+1}.{w.pid.split('.', 1)[1]}")

    def geometry_panel(self, with_scale=False) -> Panel:
        P, b, hub = self.P, self.b, self.hub
        geo = Panel("Geometry")
        g = QGridLayout()
        g.setSpacing(3)
        g.addWidget(b(Slider(hub, P("y"), vertical=True)), 0, 0, 4, 1)
        g.addWidget(b(Slider(hub, P("hbend"))), 0, 1, 1, 3)
        g.addWidget(b(Slider(hub, P("vbend"))), 1, 1, 1, 3)
        g.addWidget(b(Radio(hub, P("bend"), title=False, tall_boxes=True, row_h=34)), 2, 1)
        g.addWidget(b(Radio(hub, P("shape"), title=False, row_h=18)), 2, 2)
        g.addWidget(b(Radio(hub, P("weight"), title=False, tall_boxes=True, row_h=34)), 2, 3)
        g.addWidget(b(Slider(hub, P("x"))), 3, 1, 1, 3)
        if with_scale:
            g.addWidget(b(Slider(hub, P("scale"), vertical=True)), 0, 4, 4, 1)
        geo.body.addLayout(g)
        return geo

    def presentation_panel(self, extra=None) -> Panel:
        P, b, hub = self.P, self.b, self.hub
        pres = Panel("Presentation")
        row = QHBoxLayout()
        mir = QVBoxLayout()
        mir.setSpacing(2)
        mir.addWidget(b(Slider(hub, P("xmirror"))))
        mir.addWidget(b(Radio(hub, P("xmirror_side"), horizontal=True, title=False, row_h=18)))
        mir.addWidget(b(Slider(hub, P("ymirror"))))
        mir.addWidget(b(Radio(hub, P("ymirror_side"), horizontal=True, title=False, row_h=18)))
        mir.addWidget(b(Radio(hub, P("clear"), horizontal=True, title=False, row_h=18)))
        if extra:
            for w in extra:
                mir.addWidget(w)
        row.addLayout(mir, 3)
        row.addWidget(b(Radio(hub, P("blend"), row_h=18, columns=2)), 4)
        pres.body.addLayout(row, 1)
        pres.body.addWidget(b(Slider(hub, P("volume"))))
        return pres


# ---------------------------------------------------------------- Arabesque
class ArabesqueTab(PartTab):
    kind = "ar"

    def __init__(self, hub, parent=None):
        super().__init__(hub, parent)
        P, b = self.P, self.b
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(6)
        root.addLayout(top, 1)
        bottom = QHBoxLayout()
        bottom.setSpacing(6)
        root.addLayout(bottom, 1)

        mod = Panel("Modulation")
        mod.body.addWidget(b(Radio(hub, P("rot_mode"), horizontal=True, title=False, row_h=20)))
        for k in ("rot_speed", "rot_inc", "rad_amount", "rad_speed", "rad_inc"):
            mod.body.addWidget(b(Slider(hub, P(k))))
        top.addWidget(mod, 3)

        rec = Panel("Recursion")
        rec.body.addWidget(b(NumberBox(hub, P("depth"))))
        rec.body.addWidget(b(Slider(hub, P("increment"))))
        rec.body.addWidget(b(Slider(hub, P("zoom"))))
        rec.body.addWidget(b(Slider(hub, P("width"))))
        rec.body.addStretch(1)
        top.addWidget(rec, 2)

        fn = Panel("Function")
        fr = QHBoxLayout()
        fr.addWidget(b(Radio(hub, P("fx_mode"), row_h=22)))
        fr.addWidget(b(Radio(hub, P("fcomb"), row_h=22)), 2)
        fr.addWidget(b(Radio(hub, P("fy_mode"), row_h=22)))
        fn.body.addLayout(fr)
        fn.body.addStretch(1)
        top.addWidget(fn, 3)

        col = Panel("Color")
        cg = QGridLayout()
        cg.setSpacing(2)
        for r, c in enumerate("abc"):
            for i, k in enumerate(("vol", "freq", "base", "phase")):
                cg.addWidget(b(Knob(hub, P(f"{c}_{k}"), size=30)), r, i)
            cg.addWidget(b(Radio(hub, P(f"{c}_wave"), row_h=13, columns=2)), r, 4)
        col.body.addLayout(cg, 1)
        col.body.addWidget(b(Radio(hub, P("color_mode"), horizontal=True, title=False, row_h=18)))
        top.addWidget(col, 5)

        bottom.addWidget(self.geometry_panel(), 4)
        draw = Panel("Drawing")
        draw.body.addWidget(b(Radio(hub, P("line_mode"), tall_boxes=True, row_h=30, title=False)))
        draw.body.addWidget(b(Radio(hub, P("draw_mode"), tall_boxes=True, row_h=30, title=False)))
        draw.body.addStretch(1)
        bottom.addWidget(draw, 2)
        bottom.addWidget(self.presentation_panel(), 5)

    def build_system(self) -> Panel:
        p = Panel("System")
        p.body.addWidget(self.b(Radio(self.hub, self.P("online"), title=False, tall_boxes=True, row_h=30)))
        p.body.addStretch(1)
        p.setFixedWidth(130)
        return p

    def build_shape(self) -> Panel:
        p = Panel("Shape")
        p.body.addWidget(self.b(Radio(self.hub, self.P("form"), title=False, row_h=20, columns=2)), 1)
        p.body.addWidget(self.b(NumberBox(self.hub, self.P("order"))))
        p.setFixedWidth(250)
        return p


# ---------------------------------------------------------------- Figure
class FigureTab(PartTab):
    kind = "fig"

    def __init__(self, hub, figures, parent=None):
        super().__init__(hub, parent)
        self.figures = figures
        P, b = self.P, self.b
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)

        frames = Panel("Frames")
        fg = QGridLayout()
        fg.setSpacing(3)
        self.editor = BitmapEditor(figures[0])
        fg.addWidget(b(Slider(hub, P("y"), "Y", vertical=True)), 0, 0)
        fg.addWidget(self.editor, 0, 1)
        fg.addWidget(b(Slider(hub, P("scale"), vertical=True)), 0, 2)
        fg.addWidget(b(Slider(hub, P("x"), "X")), 1, 1)
        fg.setColumnStretch(1, 1)
        frames.body.addLayout(fg)
        root.addWidget(frames, 5)

        pos = Panel("Position")
        for lfo in ("xlfo", "ylfo"):
            row = QHBoxLayout()
            row.setSpacing(2)
            for k in ("amount", "freq", "phase"):
                row.addWidget(b(Knob(hub, P(f"{lfo}_{k}"), size=34)))
            pos.body.addLayout(row)
            pos.body.addWidget(b(Radio(hub, P(f"{lfo}_wave"), row_h=16, columns=2)))
            pos.body.addWidget(b(Slider(hub, P(f"{lfo}_rand"))))
        root.addWidget(pos, 3)

        right = QVBoxLayout()
        right.setSpacing(6)
        right.addWidget(self.geometry_panel(), 2)
        scale = Panel("Scale LFO")
        srow = QHBoxLayout()
        srow.setSpacing(2)
        for k, lab in (("amount", "Vol"), ("freq", "Freq"), ("phase", "Phase")):
            srow.addWidget(b(Knob(hub, P(f"slfo_{k}"), lab, size=30)))
        srow.addWidget(b(Radio(hub, P("slfo_wave"), row_h=13, columns=2)), 2)
        scale.body.addLayout(srow)
        scale.body.addWidget(b(Slider(hub, P("slfo_rand"))))
        right.addWidget(scale, 1)
        root.addLayout(right, 4)
        root.addWidget(self.presentation_panel([b(Slider(hub, P("threshold")))]), 4)

    def select_part(self, n: int):
        super().select_part(n)
        self.editor.set_model(self.figures[n])

    def build_playback(self) -> Panel:
        p = Panel("Playback")
        row = QHBoxLayout()
        row.addWidget(self.b(Radio(self.hub, self.P("anim_mode"), title=False, row_h=24)))
        row.addWidget(self.b(Radio(self.hub, self.P("mode"), title=False, row_h=24)))
        p.body.addLayout(row)
        p.body.addWidget(self.b(Slider(self.hub, self.P("anim_rate"))))
        p.body.addWidget(self.b(Slider(self.hub, self.P("size"))))
        p.setFixedWidth(290)
        return p

    def build_figure_panel(self) -> Panel:
        p = Panel("Figure")
        p.body.addWidget(self.b(Radio(self.hub, self.P("online"), title=False, row_h=22)))
        for text, fn in (("Load GIF...", self.load_gif), ("Import Image...", self.import_image),
                         ("Save Figure...", self.save_figure), ("Load Figure...", self.load_figure)):
            btn = QPushButton(text)
            btn.clicked.connect(fn)
            p.body.addWidget(btn)
        p.body.addStretch(1)
        p.setFixedWidth(250)
        return p

    @property
    def model(self):
        return self.figures[self.part]

    def _after_load(self):
        self.editor.set_model(self.model)

    def load_gif(self):
        path, _ = QFileDialog.getOpenFileName(self, "Load GIF", "", "GIF / images (*.gif *.png *.jpg *.jpeg *.bmp)")
        if path and self.model.load_gif(path):
            self._after_load()

    def import_image(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import image into frame", "",
                                              "Images (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff)")
        if path and self.model.import_image(path):
            self._after_load()

    def save_figure(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save figure", "figure.bfig", "Bummyscope figure (*.bfig)")
        if path:
            self.model.save(path)

    def load_figure(self):
        path, _ = QFileDialog.getOpenFileName(self, "Load figure", "", "Bummyscope figure (*.bfig)")
        if path:
            self.model.load(path)
            self._after_load()
