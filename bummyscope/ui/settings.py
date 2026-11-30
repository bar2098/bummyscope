"""Settings window: MIDI controllers + mappings, audio input, video, output, system info."""
from __future__ import annotations

import platform

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QGroupBox, QHBoxLayout, QHeaderView,
                               QLabel, QListWidget, QListWidgetItem, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout)

from ..params import REGISTRY, RESOLUTIONS
from ..sources import list_capture_devices


class SettingsDialog(QDialog):
    def __init__(self, app_window, parent=None):
        super().__init__(parent)
        self.win = app_window
        self.setWindowTitle("Settings")
        self.resize(760, 720)
        lay = QVBoxLayout(self)

        # ---------------------------------------------------------------- MIDI
        midi = QGroupBox("MIDI Controllers")
        ml = QVBoxLayout(midi)
        ml.addWidget(QLabel("Tick the controllers to listen to. Right-click any knob/slider/toggle "
                            "in the main window and choose MIDI Learn, then move a control."))
        self.ports = QListWidget()
        self.ports.setMaximumHeight(110)
        ml.addWidget(self.ports)
        hb = QHBoxLayout()
        b_refresh, b_apply = QPushButton("Refresh"), QPushButton("Connect Selected")
        b_refresh.clicked.connect(self.refresh_ports)
        b_apply.clicked.connect(self.apply_ports)
        self.midi_status = QLabel("")
        hb.addWidget(b_refresh)
        hb.addWidget(b_apply)
        hb.addWidget(self.midi_status, 1)
        ml.addLayout(hb)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Control", "Parameter", ""])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        ml.addWidget(self.table, 1)
        hb2 = QHBoxLayout()
        for text, fn in (("Save Mappings", self.save_map), ("Load Mappings...", self.load_map),
                         ("Export Mappings...", self.export_map), ("Clear All", self.clear_map)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            hb2.addWidget(b)
        ml.addLayout(hb2)
        lay.addWidget(midi, 3)

        # ---------------------------------------------------------------- audio
        audio = QGroupBox("Audio Input")
        al = QHBoxLayout(audio)
        self.audio_combo = QComboBox()
        self.audio_combo.addItem("Off", None)
        for idx, name in self.win.engine.audio.devices():
            self.audio_combo.addItem(name, idx)
        self.audio_combo.currentIndexChanged.connect(self.apply_audio)
        self.audio_status = QLabel("")
        al.addWidget(self.audio_combo, 2)
        al.addWidget(self.audio_status, 1)
        lay.addWidget(audio)

        # ---------------------------------------------------------------- video
        video = QGroupBox("Video")
        vl = QHBoxLayout(video)
        vl.addWidget(QLabel("Render resolution"))
        self.res_combo = QComboBox()
        self.res_combo.addItems(RESOLUTIONS)
        self.res_combo.setCurrentIndex(int(self.win.state["setup.res"]))
        self.res_combo.currentIndexChanged.connect(lambda i: self.win.state.set("setup.res", i))
        vl.addWidget(self.res_combo)
        vl.addWidget(QLabel("Capture devices:"))
        self.cap_label = QLabel(", ".join(f"{i}: {n}" for i, n in list_capture_devices()) or "none found")
        self.cap_label.setWordWrap(True)
        vl.addWidget(self.cap_label, 1)
        lay.addWidget(video)

        # ---------------------------------------------------------------- output / system
        out = QGroupBox("Output")
        ol = QHBoxLayout(out)
        self.screen_combo = QComboBox()
        from PySide6.QtGui import QGuiApplication
        for i, s in enumerate(QGuiApplication.screens()):
            self.screen_combo.addItem(f"{i}: {s.name()} {s.size().width()}x{s.size().height()}", i)
        b_full = QPushButton("Fullscreen Output On Screen")
        b_full.clicked.connect(lambda: self.win.fullscreen_output(self.screen_combo.currentData()))
        ol.addWidget(self.screen_combo, 1)
        ol.addWidget(b_full)
        lay.addWidget(out)

        info = QLabel(f"{self.win.driver.renderer_info}\n{platform.system()} {platform.release()} "
                      f"{platform.machine()} | Python {platform.python_version()}")
        info.setStyleSheet("color:#a39a91;")
        lay.addWidget(info)

        self.win.mapper.on_change.append(self.refresh_table)
        self.refresh_ports()
        self.refresh_table()

    # ---------------------------------------------------------------- MIDI
    def refresh_ports(self):
        self.ports.clear()
        connected = set(self.win.midi_ports.ports)
        names = self.win.midi_ports.probe_inputs()
        if names is None:
            self.midi_status.setText("MIDI service unavailable - try Refresh")
            return
        for name in names:
            it = QListWidgetItem(name)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if name in connected else Qt.Unchecked)
            self.ports.addItem(it)
        self.midi_status.setText(f"{len(names)} input(s) found, {len(connected)} connected")

    def apply_ports(self):
        names = [self.ports.item(i).text() for i in range(self.ports.count())
                 if self.ports.item(i).checkState() == Qt.Checked]
        self.win.connect_midi(names)
        self.refresh_ports()

    def refresh_table(self):
        m = self.win.mapper.map
        self.table.setRowCount(len(m))
        for row, (key, pid) in enumerate(sorted(m.items(), key=lambda kv: kv[1])):
            self.table.setItem(row, 0, QTableWidgetItem(key.label()))
            p = REGISTRY.get(pid)
            self.table.setItem(row, 1, QTableWidgetItem(f"{pid}  ({p.label})" if p else pid))
            b = QPushButton("Remove")
            b.clicked.connect(lambda _=0, k=key: self._remove(k))
            self.table.setCellWidget(row, 2, b)

    def _remove(self, key):
        self.win.mapper.map.pop(key, None)
        self.win.mapper._changed()

    def save_map(self):
        self.win.mapper.save()
        self.midi_status.setText("Mappings saved")

    def load_map(self):
        path, _ = QFileDialog.getOpenFileName(self, "Load MIDI mappings", "", "JSON (*.json)")
        if path:
            with open(path) as f:
                self.win.mapper.load_json(f.read())

    def export_map(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export MIDI mappings", "midi_map.json", "JSON (*.json)")
        if path:
            with open(path, "w") as f:
                f.write(self.win.mapper.to_json())

    def clear_map(self):
        self.win.mapper.map.clear()
        self.win.mapper._changed()

    # ---------------------------------------------------------------- audio
    def apply_audio(self):
        dev = self.audio_combo.currentData()
        a = self.win.engine.audio
        if dev is None:
            a.stop()
            self.audio_status.setText("off")
        else:
            ok = a.start(dev)
            self.audio_status.setText("running" if ok else a.error)
