"""Source tab: per-layer input, keying (Alpha), Geometry, Presentation, Updating, File Playback.

All controls are built once for layer 1 and re-targeted when another layer
thumbnail is selected.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QInputDialog, QLabel,
                               QPushButton, QVBoxLayout, QWidget)

from ..sources import list_capture_devices
from .keypicker import KeyColorWidget, PickKeyDialog, apply_key_color
from .widgets import Bound, NumberBox, Panel, Radio, Slider, font

VIDEO_FILTER = "Media (*.mp4 *.mov *.m4v *.avi *.mkv *.webm *.mpg *.mpeg *.gif *.png *.jpg *.jpeg *.bmp *.tif *.tiff);;All files (*)"


class SourceTab(QWidget):
    snatch_requested = Signal(object)   # current BGR frame of the selected layer

    def __init__(self, hub, engine, parent=None):
        super().__init__(parent)
        self.hub = hub
        self.engine = engine
        self.layer = 0
        self.bound: list[Bound] = []
        L = lambda key: f"layer1.{key}"

        def b(w):
            self.bound.append(w)
            return w

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)
        row = QHBoxLayout()
        row.setSpacing(6)
        root.addLayout(row, 3)

        # ---- Alpha (keying)
        alpha = Panel("Alpha")
        top = QHBoxLayout()
        top.addWidget(b(Radio(hub, L("key_mode"), "Key", row_h=24)), 2)
        for c in "hsv":
            top.addWidget(b(Slider(hub, L(f"key_{c}"), vertical=True)))
        alpha.body.addLayout(top, 1)
        self.key_color = b(KeyColorWidget(hub, L("key_h")))
        self.key_color.pick_requested.connect(self.pick_key_color)
        alpha.body.addWidget(self.key_color)
        alpha.body.addWidget(b(Slider(hub, L("key_thresh"))))
        two = QHBoxLayout()
        two.addWidget(b(Slider(hub, L("key_soft"))))
        two.addWidget(b(Slider(hub, L("key_spill"))))
        alpha.body.addLayout(two)
        alpha.body.addWidget(b(Radio(hub, L("key_invert"), horizontal=True, title=False, row_h=18)))
        row.addWidget(alpha, 4)

        # ---- Geometry
        geo = Panel("Geometry")
        g = QGridLayout()
        g.setSpacing(4)
        g.addWidget(b(Slider(hub, L("y"), vertical=True)), 0, 0, 5, 1)
        g.addWidget(b(Slider(hub, L("hbend"))), 0, 1, 1, 3)
        g.addWidget(b(Slider(hub, L("vbend"))), 1, 1, 1, 3)
        g.addWidget(b(Radio(hub, L("bend"), title=False, tall_boxes=True, row_h=40)), 2, 1)
        g.addWidget(b(Radio(hub, L("shape"), title=False, row_h=21)), 2, 2)
        g.addWidget(b(Radio(hub, L("weight"), title=False, tall_boxes=True, row_h=40)), 2, 3)
        g.addWidget(b(Slider(hub, L("x"))), 3, 1, 1, 3)
        g.addWidget(b(Slider(hub, L("rotate"))), 4, 1, 1, 3)
        g.addWidget(b(Slider(hub, L("scale"), vertical=True)), 0, 4, 5, 1)
        geo.body.addLayout(g)
        row.addWidget(geo, 6)

        # ---- Presentation
        pres = Panel("Presentation")
        pl = QHBoxLayout()
        mirrors = QVBoxLayout()
        mirrors.setSpacing(3)
        mirrors.addWidget(b(Slider(hub, L("xmirror"))))
        mirrors.addWidget(b(Radio(hub, L("xmirror_side"), title=False, row_h=20)))
        mirrors.addWidget(b(Slider(hub, L("ymirror"))))
        mirrors.addWidget(b(Radio(hub, L("ymirror_side"), title=False, row_h=20)))
        pl.addLayout(mirrors, 2)
        pl.addWidget(b(Radio(hub, L("blend"), row_h=19)), 2)
        pres.body.addLayout(pl, 1)
        pres.body.addWidget(b(Slider(hub, L("volume"))))
        row.addWidget(pres, 5)

        # ---- Updating + color
        upd = Panel("Updating")
        upd.body.addWidget(b(Radio(hub, L("play"), title=False, tall_boxes=True, row_h=30)))
        upd.body.addWidget(b(Radio(hub, L("clear"), title=False, tall_boxes=True, row_h=30)))
        upd.body.addWidget(b(NumberBox(hub, L("frame_skip"))))
        cg = QGridLayout()
        cg.setSpacing(3)
        for k, (r, c) in zip(("hue", "sat", "bright", "contrast"), [(0, 0), (0, 1), (1, 0), (1, 1)]):
            cg.addWidget(b(Slider(hub, L(k))), r, c)
        upd.body.addLayout(cg)
        snatch = QPushButton("Snatch Frame to Figure")
        snatch.setMinimumHeight(34)
        snatch.clicked.connect(lambda: self.snatch_requested.emit(self.engine.sources[self.layer].latest()[0]))
        upd.body.addWidget(snatch)
        upd.body.addStretch(1)
        row.addWidget(upd, 4)

        # ---- File Playback
        fp = Panel("File Playback")
        r1 = QHBoxLayout()
        r1.addWidget(b(Radio(hub, L("loop"), title=False, tall_boxes=True, row_h=28)), 1)
        self.position = b(Slider(hub, L("position")))
        r1.addWidget(self.position, 6)
        self.numbers = QLabel("0\n0\n0")
        self.numbers.setFont(font(12, True))
        self.numbers.setAlignment(Qt.AlignCenter)
        self.numbers.setFixedWidth(90)
        r1.addWidget(self.numbers)
        r1.addWidget(b(Slider(hub, L("speed"))), 2)
        fp.body.addLayout(r1)
        for key in ("loop_start", "loop_end"):
            r = QHBoxLayout()
            nudge_dn, cur = QPushButton("<<"), QPushButton("Cur")
            s = b(Slider(hub, L(key)))
            set_b, nudge_up = QPushButton("Set"), QPushButton(">>")
            for btn in (nudge_dn, cur, set_b, nudge_up):
                btn.setFixedSize(70, 40)
            nudge_dn.clicked.connect(lambda _=0, k=key: self._nudge(k, -0.01))
            nudge_up.clicked.connect(lambda _=0, k=key: self._nudge(k, 0.01))
            cur.clicked.connect(lambda _=0, k=key: self._goto(k))
            set_b.clicked.connect(lambda _=0, k=key: self._set_here(k))
            for w in (nudge_dn, cur):
                r.addWidget(w)
            r.addWidget(s, 1)
            for w in (set_b, nudge_up):
                r.addWidget(w)
            fp.body.addLayout(r)
        fp.setMaximumHeight(250)
        root.addWidget(fp, 1)

    # ------------------------------------------------------------ header panels
    def build_info(self) -> Panel:
        info = Panel("Info")
        self.info = QLabel("")
        self.info.setFont(font(11))
        self.info.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.info.setWordWrap(True)
        self.info.setStyleSheet("background:#000; padding:6px; border-radius:3px;")
        info.body.addWidget(self.info, 1)
        info.setFixedWidth(290)
        return info

    def build_source_panel(self) -> Panel:
        sp = Panel("Source")
        # Online/Offline: show or hide this layer without unloading its video
        self.online = Radio(self.hub, "layer1.online", title=False, tall_boxes=True, row_h=30)
        self.bound.append(self.online)
        sp.body.addWidget(self.online)
        hb0 = QHBoxLayout()
        load = QPushButton("Open File...")
        load.clicked.connect(self.load_file)
        stream = QPushButton("Open Stream...")
        stream.clicked.connect(self.open_stream)
        hb0.addWidget(load)
        hb0.addWidget(stream)
        sp.body.addLayout(hb0)
        self.device_combo = QComboBox()
        sp.body.addWidget(self.device_combo)
        hb = QHBoxLayout()
        openb, scan = QPushButton("Open Capture"), QPushButton("Scan")
        openb.clicked.connect(self.open_capture)
        scan.clicked.connect(self.scan_devices)
        hb.addWidget(openb, 2)
        hb.addWidget(scan, 1)
        sp.body.addLayout(hb)
        close = QPushButton("Close Input")
        close.clicked.connect(lambda: self.hub.state.set(self._pid("source"), 0))
        sp.body.addWidget(close)
        sp.body.addStretch(1)
        sp.setFixedWidth(250)
        self.scan_devices()
        return sp

    # ------------------------------------------------------------ actions
    def select_layer(self, n: int):
        self.layer = n
        for w in self.bound:
            key = w.pid.split(".", 1)[1]
            w.retarget(f"layer{n+1}.{key}")

    def _pid(self, key):
        return f"layer{self.layer+1}.{key}"

    def _nudge(self, key, d):
        self.hub.state.set(self._pid(key), self.hub.state[self._pid(key)] + d)

    def _goto(self, key):
        self.hub.state.set(self._pid("position"), self.hub.state[self._pid(key)])

    def _set_here(self, key):
        self.hub.state.set(self._pid(key), self.engine.sources[self.layer].position)

    def load_file(self):
        path, _ = QFileDialog.getOpenFileName(self, f"Load media into layer {self.layer+1}", "", VIDEO_FILTER)
        if path:
            self.engine.open_file(self.layer, path)

    def pick_key_color(self):
        """Eyedropper: click a color in this layer's current frame to key it out."""
        frame, _ = self.engine.sources[self.layer].latest()
        if frame is None:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.information(self, "Pick key color",
                                    f"Layer {self.layer + 1} has no video yet. Open a file or capture first.")
            return
        dlg = PickKeyDialog(frame.copy(), self.layer + 1, self)
        if dlg.exec() and dlg.color is not None:
            apply_key_color(self.hub.state, f"layer{self.layer + 1}.", dlg.color)

    def open_stream(self):
        url, ok = QInputDialog.getText(self, f"Open stream into layer {self.layer+1}",
                                       "Stream URL (rtsp://, http://, udp://, srt://):",
                                       text=self.hub.state.strings.get("last_stream", ""))
        if ok and url.strip():
            from ..sources import redact_url
            # remembered for convenience, but with any password removed
            self.hub.state.strings["last_stream"] = redact_url(url.strip())
            self.engine.open_file(self.layer, url.strip())

    def scan_devices(self):
        self.device_combo.clear()
        for idx, name in list_capture_devices():
            self.device_combo.addItem(f"{idx}: {name}", idx)

    def open_capture(self):
        idx = self.device_combo.currentData()
        if idx is not None:
            self.engine.open_capture(self.layer, int(idx))

    def refresh(self, driver):
        """Called ~10x/s: live position + info text."""
        src = self.engine.sources[self.layer]
        pos_pid = self._pid("position")
        if src.kind == "file":
            self.hub.state.set(pos_pid, src.position, notify=False)
            self.position.on_value(self.hub.state[pos_pid])
        self.numbers.setText(f"{src.pos_frame}\n{src.frame_count}\n{src.fps:.0f}")
        frame, _ = src.latest()
        res = f"{frame.shape[1]}x{frame.shape[0]}" if frame is not None else "-"
        rw, rh = self.engine.renderer.size
        self.info.setText(
            f"Layer {self.layer+1}\n"
            f"Input: {src.kind}  {src.name}\n"
            f"Frame: {res}\n"
            f"{src.error}\n\n"
            f"Render: {rw}x{rh}\n"
            f"Engine: {self.engine.fps:4.1f} fps  {driver.render_ms:4.1f} ms\n"
            f"{driver.renderer_info}"
        )
