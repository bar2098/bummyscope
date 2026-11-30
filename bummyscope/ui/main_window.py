"""Main control window + separate output window."""
from __future__ import annotations

import datetime
import threading
import json
from pathlib import Path

import cv2
from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QMainWindow, QMessageBox, QPushButton,
                               QStackedWidget, QVBoxLayout, QWidget)

from ..midi import CONFIG_DIR, MidiMapper, MidiPorts
from ..oscillators import render_synth
from ..params import GROUPS, NUM_LAYERS, ParamState, remap_layer
from ..patches import NUM_SLOTS, switch
from ..recorder import Recorder
from .extra_tab import ExtraTab
from .parts_tabs import ArabesqueTab, FigureTab
from .glview import EngineDriver, GLView
from .scaling import ScaledView
from .settings import SettingsDialog
from .source_tab import SourceTab
from .strip import ScreenStrip
from .synth_tab import SynthTab, build_synth_header
from .widgets import STYLESHEET, Hub, Panel, TabBar

SESSION_FILE = CONFIG_DIR / "session.json"
BANK_FILE = CONFIG_DIR / "patches.json"
ARMS_FILE = CONFIG_DIR / "audio_arms.json"
FIG_FILE = CONFIG_DIR / "figures.json"
TABS = ["Synthesizer", "Source", "Arabesque", "Figure", "Extra"]
SYNTH, SOURCE, ARAB, FIGURE, EXTRA = range(5)


class MidiBridge(QObject):
    """mido calls back on its own thread; hop onto the Qt main thread."""
    message = Signal(object)


class OutputWindow(QWidget):
    def __init__(self, driver):
        super().__init__()
        self.setWindowTitle("Bummyscope Output")
        self.resize(960, 720)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.view = GLView(driver)
        lay.addWidget(self.view)
        self.setStyleSheet("background:#000;")

    def mouseDoubleClickEvent(self, e):
        self.setWindowState(self.windowState() ^ Qt.WindowFullScreen)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape and self.isFullScreen():
            self.showNormal()
        elif e.key() == Qt.Key_F:
            self.setWindowState(self.windowState() ^ Qt.WindowFullScreen)


class MainWindow(QMainWindow):
    midi_ready = Signal(object)  # list of input names, or None if MIDI is unavailable
    def __init__(self, state: ParamState | None = None, restore=True):
        super().__init__()
        self.setWindowTitle("Bummyscope")
        self.setStyleSheet(STYLESHEET)
        self.state = state or ParamState()
        if restore and SESSION_FILE.exists():
            try:
                self.state.load_json(SESSION_FILE.read_text())
            except (ValueError, OSError):
                pass
        self.driver = EngineDriver(self.state, self)
        self.engine = self.driver.engine
        if restore and BANK_FILE.exists():
            try:
                self.engine.bank.load_json(BANK_FILE.read_text())
            except (ValueError, OSError):
                pass
        elif not (restore and SESSION_FILE.exists()):
            self.state.update(self.engine.bank.slots[self.engine.bank.current])
        if restore and FIG_FILE.exists():
            try:
                for fig, d in zip(self.engine.renderer.figures, json.loads(FIG_FILE.read_text())):
                    fig.from_dict(d)
            except (ValueError, OSError):
                pass
        self._patch_thumbs: dict[int, object] = {}
        self._ui_ticks = 0

        # MIDI
        self.mapper = MidiMapper(self.state, actions={
            "action.randomize": self.randomize,
            "action.next_layer": lambda: self.select_layer((self.source_tab.layer + 1) % NUM_LAYERS),
            "action.snapshot": self.snapshot,
            **{f"action.patch{i+1}": (lambda i=i: self.select_patch(i)) for i in range(NUM_SLOTS)},
        })
        self.mapper.load()
        self.bridge = MidiBridge()
        self.bridge.message.connect(self._on_midi)
        self.midi_ports = MidiPorts(self.bridge.message.emit)
        self.midi_ready.connect(self._on_midi_ready)
        # Probe + open MIDI off the UI thread (see MidiPorts.probe_inputs).
        threading.Thread(target=lambda: self.midi_ready.emit(MidiPorts.probe_inputs()), daemon=True).start()
        if ARMS_FILE.exists():
            try:
                self.engine.audio_arms.arms = json.loads(ARMS_FILE.read_text())
            except (ValueError, OSError):
                pass
        self.hub = Hub(self.state, self.mapper, self.engine.audio_arms)

        # layout
        central = QWidget()
        central.setObjectName("panelRoot")
        central.setAttribute(Qt.WA_StyledBackground, True)
        # The panel lives in a QGraphicsScene (scaling.py), so it does not inherit
        # the window's stylesheet - give it the theme directly.
        central.setStyleSheet(STYLESHEET + "#panelRoot { background: #121110; }")
        root = QVBoxLayout(central)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)
        self.root = central

        self.strip = ScreenStrip()
        self.strip.layer_clicked.connect(self._thumb_clicked)

        self.synth_tab = SynthTab(self.hub)
        self.source_tab = SourceTab(self.hub, self.engine)
        self.ar_tab = ArabesqueTab(self.hub)
        self.fig_tab = FigureTab(self.hub, self.engine.renderer.figures)
        self.extra_tab = ExtraTab(self.hub)
        self.source_tab.snatch_requested.connect(self.snatch_to_figure)

        self.header = QWidget()
        hl = QHBoxLayout(self.header)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(6)
        self.left_stack, self.right_stack = QStackedWidget(), QStackedWidget()
        self.synth_header = build_synth_header(self.hub)
        self.left_stack.addWidget(self.synth_header)
        self.left_stack.addWidget(self.source_tab.build_info())
        self.right_stack.addWidget(self._patch_panel())
        self.right_stack.addWidget(self.source_tab.build_source_panel())
        self.left_stack.addWidget(self.ar_tab.build_system())
        self.right_stack.addWidget(self.ar_tab.build_shape())
        self.left_stack.addWidget(self.fig_tab.build_playback())
        self.right_stack.addWidget(self.fig_tab.build_figure_panel())
        for s in (self.left_stack, self.right_stack):
            s.setFixedHeight(260)
        hl.addWidget(self.left_stack)
        hl.addWidget(self.strip, 1)
        hl.addWidget(self.right_stack)
        root.addWidget(self.header)

        self.body = QStackedWidget()
        for t in (self.synth_tab, self.source_tab, self.ar_tab, self.fig_tab, self.extra_tab):
            self.body.addWidget(t)
        root.addWidget(self.body, 1)

        bottom = QHBoxLayout()
        self.tabbar = TabBar(TABS)
        self.tabbar.changed.connect(self.set_tab)
        bottom.addWidget(self.tabbar, 1)
        settings_btn = QPushButton("Settings")
        settings_btn.setMinimumSize(130, 46)
        settings_btn.clicked.connect(self.open_settings)
        bottom.addWidget(settings_btn)
        root.addLayout(bottom)

        self.output = OutputWindow(self.driver)
        self.extra_tab.out_btn.toggled.connect(lambda on: self.output.setVisible(on))
        self.extra_tab.full_btn.clicked.connect(lambda: self.fullscreen_output(None))
        self.extra_tab.rec_btn.toggled.connect(self.toggle_record)
        self.extra_tab.snap_btn.clicked.connect(self.snapshot)
        self.settings_dialog = None

        self.state.listen(self._on_param)
        self._relabel_color(self.state["synth.color"])
        self.select_layer(0)
        self.set_tab(0)

        for key, fn in (("Ctrl+R", self.randomize), ("Ctrl+C", self.copy_patch), ("Ctrl+V", self.paste_patch),
                        ("Ctrl+O", self.import_patch), ("Ctrl+S", self.export_patch),
                        ("Ctrl+1", lambda: self.tabbar.set_index(0)), ("Ctrl+2", lambda: self.tabbar.set_index(1)),
                        ("Ctrl+3", lambda: self.tabbar.set_index(2)), ("Ctrl+4", lambda: self.tabbar.set_index(3)),
                        ("Ctrl+5", lambda: self.tabbar.set_index(4)), ("Ctrl+F", lambda: self.fullscreen_output(None)),
                        ("Ctrl+,", self.open_settings)):
            QShortcut(QKeySequence(key), self, fn)

        self.ui_timer = QTimer(self)
        self.ui_timer.timeout.connect(self._refresh_ui)
        self.ui_timer.start(100)
        # Scale the whole panel to the window (see scaling.py). Design size = the
        # largest tab's natural minimum, so every tab fits at every window size.
        self.view = ScaledView(central, self._design_size())
        self.setCentralWidget(self.view)
        self.resize(self._initial_size())
        self.driver.start(60)
        QTimer.singleShot(0, lambda: self.extra_tab.out_btn.setChecked(True))

    def _design_size(self):
        w = h = 0
        for i in range(self.body.count()):
            self.set_tab(i)
            self.root.layout().activate()
            m = self.root.minimumSizeHint()
            w, h = max(w, m.width()), max(h, m.height())
        self.set_tab(0)
        return QSize(w, h)

    def _initial_size(self):
        """Open at the design size, shrunk to fit the screen if needed."""
        d = self.view.design
        scr = self.screen().availableGeometry() if self.screen() else None
        if scr is None:
            return d
        s = min(1.0, scr.width() * 0.95 / d.width(), scr.height() * 0.92 / d.height())
        return QSize(int(d.width() * s), int(d.height() * s))

    # ------------------------------------------------------------ panels
    def _patch_panel(self):
        p = Panel("Patch")
        for text, fn in (("Randomize", self.randomize), ("Copy", self.copy_patch), ("Paste", self.paste_patch),
                         ("Import", self.import_patch), ("Export", self.export_patch)):
            b = QPushButton(text)
            b.setMinimumHeight(36)
            b.clicked.connect(fn)
            b.setContextMenuPolicy(Qt.CustomContextMenu)
            if text == "Randomize":
                b.customContextMenuRequested.connect(
                    lambda pos, b=b: self.hub.context_menu(b, "action.randomize", pos, resettable=False))
            p.body.addWidget(b)
        p.setFixedWidth(250)
        return p

    # ------------------------------------------------------------ navigation
    def set_tab(self, i):
        self.body.setCurrentIndex(i)
        self.header.setVisible(i != EXTRA)
        if i != EXTRA:
            self.left_stack.setCurrentIndex(i)
            self.right_stack.setCurrentIndex(i)
        # The strip's five thumbnails mean something different on each tab:
        # patch slots, source layers, arabesque parts, figure parts.
        self.strip.select(self._strip_index())
        self._update_thumbs(force=True)
        if i == EXTRA and not self.output.isVisible():
            self.extra_tab.out_btn.setChecked(True)  # the output window is the monitor

    def _strip_index(self):
        return {SYNTH: self.engine.bank.current, SOURCE: self.source_tab.layer,
                ARAB: self.ar_tab.part, FIGURE: self.fig_tab.part}.get(self.body.currentIndex(), 0)

    def select_layer(self, n):
        self.source_tab.select_layer(n)
        if self.body.currentIndex() == SOURCE:
            self.strip.select(n)

    def _thumb_clicked(self, n):
        i = self.body.currentIndex()
        if i == SYNTH:
            self.select_patch(n)
        elif i == SOURCE:
            self.select_layer(n)
        elif i == ARAB:
            self.ar_tab.select_part(n)
        elif i == FIGURE:
            self.fig_tab.select_part(n)
        self.strip.select(self._strip_index())
        self._update_thumbs(force=True)

    def snatch_to_figure(self, frame):
        """Source tab button: copy the layer's current video frame into the selected figure frame."""
        if frame is not None:
            self.engine.renderer.figures[self.fig_tab.part].snatch(frame)
            self.fig_tab.editor.refresh()

    def select_patch(self, n):
        old = self.engine.bank.current
        if n != old:
            self._patch_thumbs[old] = self._live_thumb()
        switch(self.engine.bank, self.engine.morph, self.state, n)
        if self.body.currentIndex() == SYNTH:
            self.strip.select(n)
        self._update_thumbs(force=True)

    def _live_thumb(self):
        """The synth bus only: a patch slot stores the synth, not the layers on top."""
        r = self.engine.renderer
        img = self.driver.run_in_context(lambda: r.read_texture(r.synth[0][0]))
        return cv2.resize(cv2.cvtColor(img, cv2.COLOR_RGBA2BGR), (160, 120), interpolation=cv2.INTER_AREA)

    def _patch_preview(self, i):
        """CPU preview of a stored slot (NumPy reference oscillators)."""
        if i not in self._patch_thumbs:
            vals = {**self.state.values, **self.engine.bank.slots[i]}
            rgb = render_synth(vals, 80, 60, (0.1, 0.3, 0.6), (0.2, 0.5, 0.7))
            self._patch_thumbs[i] = cv2.cvtColor((rgb * 255).clip(0, 255).astype("uint8"), cv2.COLOR_RGB2BGR)
        return self._patch_thumbs[i]

    def _update_thumbs(self, force=False):
        i = self.body.currentIndex()
        if i == ARAB:
            if force or self._ui_ticks % 3 == 0:
                for n, t in enumerate(self.strip.thumbs):
                    t.off = False
                    t.set_frame(self._part_thumb(n) if self.state[f"ar{n+1}.online"] else None)
            return
        if i != SOURCE:
            for t in self.strip.thumbs:
                t.off = False
        if i == FIGURE:
            for n, t in enumerate(self.strip.thumbs):
                fig = self.engine.renderer.figures[n]
                t.set_frame(cv2.cvtColor(fig.frame, cv2.COLOR_RGB2BGR))
            return
        if i == SYNTH:
            cur = self.engine.bank.current
            for i, t in enumerate(self.strip.thumbs):
                if i == cur:
                    if force or self._ui_ticks % 5 == 0:
                        t.set_frame(self._live_thumb())
                elif force or t.image is None:
                    t.set_frame(self._patch_preview(i))
        elif i == SOURCE:
            for n, src in enumerate(self.engine.sources):
                t = self.strip.thumbs[n]
                t.off = src.kind != "off" and self.state[f"layer{n+1}.online"] == 0
                t.set_frame(src.latest()[0])

    def _part_thumb(self, n):
        r = self.engine.renderer
        img = self.driver.run_in_context(lambda: r.read_texture(r.ar_src[n][0]))
        return cv2.resize(cv2.cvtColor(img, cv2.COLOR_RGBA2BGR), (160, 120), interpolation=cv2.INTER_AREA)

    def open_settings(self):
        if self.settings_dialog is None:
            self.settings_dialog = SettingsDialog(self, self)
            self.settings_dialog.setStyleSheet(STYLESHEET)
        self.settings_dialog.refresh_ports()
        self.settings_dialog.show()
        self.settings_dialog.raise_()

    def toggle_output(self):
        self.extra_tab.out_btn.setChecked(not self.output.isVisible())

    def fullscreen_output(self, screen_index):
        screens = QGuiApplication.screens()
        if screen_index is None:
            screen_index = len(screens) - 1  # prefer an external display
        self.output.show()
        self.output.setScreen(screens[screen_index])
        self.output.move(screens[screen_index].geometry().topLeft())
        self.output.showFullScreen()
        self.extra_tab.out_btn.setChecked(True)

    # ------------------------------------------------------------ params / MIDI
    def _on_param(self, pid, value):
        if pid == "synth.color":
            self._relabel_color(value)

    def _relabel_color(self, mode):
        names = "RGB" if mode == 1 else "HSV"
        for s, n in zip(self.synth_header.base_sliders, names):
            s.label = "B" + n
            s.update()
        for col in self.synth_tab.columns:
            for s, n in zip(col.route, names):
                s.label = n
                s.update()

    def _on_midi_ready(self, names):
        if names:
            self.connect_midi(None)
        elif names is None:
            self.statusBar().showMessage("MIDI unavailable (OS MIDI service did not respond)", 8000)

    def connect_midi(self, names):
        try:
            self.midi_ports.open(names)
        except Exception as e:  # no MIDI backend available
            self.midi_ports.error = str(e)

    def _on_midi(self, msg):
        self.mapper.handle(msg)

    # ------------------------------------------------------------ patch
    def _scope_ids(self):
        i = self.body.currentIndex()
        if i == SYNTH:
            return GROUPS["synth"]()
        if i == SOURCE:
            return GROUPS["layer"](self.source_tab.layer + 1)
        if i == ARAB:
            return GROUPS["arabesque"](self.ar_tab.part + 1)
        if i == FIGURE:
            return GROUPS["figure"](self.fig_tab.part + 1)
        return GROUPS["extra"]()

    def _clip_kind(self):
        return {SOURCE: ("layer", self.source_tab), ARAB: ("ar", self.ar_tab),
                FIGURE: ("fig", self.fig_tab)}.get(self.body.currentIndex())

    def randomize(self):
        self.state.randomize(self._scope_ids())

    def copy_patch(self):
        data = {"bummyscope_clip": self.state.snapshot(self._scope_ids())}
        kind = self._clip_kind()
        if kind:
            tab = kind[1]
            data["kind"] = kind[0]
            data["layer"] = (tab.layer if kind[0] == "layer" else tab.part) + 1
        QGuiApplication.clipboard().setText(json.dumps(data))

    def paste_patch(self):
        try:
            data = json.loads(QGuiApplication.clipboard().text())
            vals = data["bummyscope_clip"]
        except (ValueError, KeyError, TypeError):
            return
        kind = self._clip_kind()
        if "layer" in data and kind and data.get("kind", "layer") == kind[0]:
            tab = kind[1]
            dst = (tab.layer if kind[0] == "layer" else tab.part) + 1
            vals = remap_layer(vals, data["layer"], dst, kind[0])
        self.state.update(vals)

    def import_patch(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import patch", "", "Bummyscope patch (*.json)")
        if path:
            self.load_patch_json(Path(path).read_text())

    def patch_json(self) -> str:
        """Everything: current params plus all four synth slots."""
        self.engine.bank.store(self.state)
        data = json.loads(self.state.to_json())
        data["patch_bank"] = json.loads(self.engine.bank.to_json())
        data["figures"] = [f.to_dict() for f in self.engine.renderer.figures]
        return json.dumps(data, indent=1)

    def load_patch_json(self, text: str):
        data = json.loads(text)
        self.engine.morph.cancel()
        self.state.load_json(text)
        if "patch_bank" in data:
            self.engine.bank.load_json(json.dumps(data["patch_bank"]))
        for fig, d in zip(self.engine.renderer.figures, data.get("figures", [])):
            fig.from_dict(d)
        self.fig_tab.select_part(self.fig_tab.part)
        self._patch_thumbs.clear()
        self.set_tab(self.body.currentIndex())

    def export_patch(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export patch", "patch.json", "Bummyscope patch (*.json)")
        if path:
            Path(path).write_text(self.patch_json())

    # ------------------------------------------------------------ output capture
    def snapshot(self):
        img = self.driver.run_in_context(self.engine.renderer.read_output)
        path = Path.home() / "Pictures" / f"bummyscope-{datetime.datetime.now():%Y%m%d-%H%M%S}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(path), cv2.cvtColor(img, cv2.COLOR_RGB2BGR))
        self.statusBar().showMessage(f"Saved {path}", 4000)

    def toggle_record(self, on):
        if on:
            path = Path.home() / "Movies" / f"bummyscope-{datetime.datetime.now():%Y%m%d-%H%M%S}.mp4"
            path.parent.mkdir(parents=True, exist_ok=True)
            rec = Recorder(str(path), self.engine.renderer.out_size, 60)
            if not rec.ok:
                QMessageBox.warning(self, "Record", "Could not open video writer")
                self.extra_tab.rec_btn.setChecked(False)
                return
            self.engine.recorder = rec
            self.extra_tab.rec_btn.setText("Recording...")
        elif self.engine.recorder is not None:
            rec, self.engine.recorder = self.engine.recorder, None
            rec.stop()
            self.extra_tab.rec_btn.setText("Record")
            self.statusBar().showMessage(f"Saved {rec.path} ({rec.frames} frames)", 6000)

    # ------------------------------------------------------------ periodic UI
    def _refresh_ui(self):
        self._ui_ticks += 1
        self._update_thumbs()
        self.source_tab.refresh(self.driver)
        if self.body.currentIndex() == EXTRA:
            self.extra_tab.refresh(self.engine.audio)

    def closeEvent(self, e):
        self.ui_timer.stop()
        if self.engine.recorder is not None:
            self.toggle_record(False)
        try:
            SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)
            SESSION_FILE.write_text(self.state.to_json())
            self.engine.bank.store(self.state)
            BANK_FILE.write_text(self.engine.bank.to_json())
            ARMS_FILE.write_text(json.dumps(self.engine.audio_arms.arms))
            FIG_FILE.write_text(json.dumps([f.to_dict() for f in self.engine.renderer.figures]))
            self.mapper.save()
        except OSError:
            pass
        self.midi_ports.close()
        self.driver.shutdown()
        self.output.close()
        super().closeEvent(e)
