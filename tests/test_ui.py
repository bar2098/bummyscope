"""UI tests: build the real main window (not shown) and drive widgets with QTest."""
import json

import mido
import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QGuiApplication, QSurfaceFormat
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="module")
def app():
    from bummyscope.ui.glview import gl_format
    QSurfaceFormat.setDefaultFormat(gl_format())
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    a = QApplication.instance() or QApplication([])
    yield a


@pytest.fixture
def win(app, tmp_path, monkeypatch):
    import bummyscope.midi as midi
    import bummyscope.ui.main_window as mw
    monkeypatch.setattr(midi, "MIDI_FILE", tmp_path / "midi.json")
    monkeypatch.setattr(mw, "SESSION_FILE", tmp_path / "session.json")
    w = mw.MainWindow(restore=False)
    w.mapper.map.clear()
    w.driver.timer.stop()
    yield w
    w.close()


def find(win, cls, pid):
    from bummyscope.ui.widgets import Bound
    for wdg in win.root.findChildren(cls):
        if isinstance(wdg, Bound) and wdg.pid == pid:
            return wdg
    raise LookupError(pid)


def test_engine_ticks_in_app(win):
    win.state.set("osc1.v", 1.0)
    win.state.set("osc1.xfreq", 3.0)
    for _ in range(3):
        win.driver.tick()
    assert win.driver.output_glo != 0
    img = win.driver.run_in_context(win.engine.renderer.read_output)
    assert img.mean() > 5


def test_every_param_with_ui_is_bound(win):
    from bummyscope.params import REGISTRY
    from bummyscope.ui.widgets import Bound
    bound = {w.pid for w in win.root.findChildren(Bound)}
    missing = [k for k in REGISTRY if k not in bound and not k.startswith(("layer2", "layer3", "layer4", "layer5", "ar2", "ar3", "ar4", "ar5",
                                         "fig2", "fig3", "fig4", "fig5"))
               and k not in ("layer1.device", "layer1.source", "setup.res")]  # set by dialogs / Open-Close
    assert missing == []


def test_knob_drag_changes_param(win):
    from bummyscope.ui.widgets import Knob
    k = find(win, Knob, "osc1.xvol")
    win.state.set("osc1.xvol", 0.2)
    c = k.rect().center()
    QTest.mousePress(k, Qt.LeftButton, pos=c)
    QTest.mouseMove(k, c - QPoint(0, 40))
    QTest.mouseRelease(k, Qt.LeftButton, pos=c - QPoint(0, 40))
    assert win.state["osc1.xvol"] > 0.35
    QTest.mouseDClick(k, Qt.LeftButton, pos=c)
    assert win.state["osc1.xvol"] == 0.7  # default


def test_radio_click_and_external_update(win):
    from bummyscope.ui.widgets import Radio
    r = find(win, Radio, "osc2.xwave")
    win.resize(1700, 1100)
    win.show()
    QTest.qWait(50)
    rows = r._rows(r._content)
    QTest.mouseClick(r, Qt.LeftButton, pos=rows[6].center().toPoint())
    assert win.state["osc2.xwave"] == 6  # LORENZ
    win.state.set("osc2.xwave", 2)
    assert r.value == 2


def test_slider_click(win):
    from bummyscope.ui.widgets import Slider
    win.show()
    QTest.qWait(50)
    s = find(win, Slider, "osc1.h")
    t = s._track(s._content)
    QTest.mouseClick(s, Qt.LeftButton, pos=QPoint(int(t.right()), int(t.top())))
    assert win.state["osc1.h"] > 0.9


def test_layer_select_retargets(win):
    from bummyscope.ui.widgets import Slider
    win.select_layer(2)
    s = [w for w in win.source_tab.bound if w.pid.endswith(".volume")][0]
    assert s.pid == "layer3.volume"
    win.state.set("layer3.volume", 0.3)
    assert s.value == 0.3
    win.state.set("layer1.volume", 0.9)
    assert s.value == 0.3


def test_midi_learn_through_ui(win):
    win.mapper.learn("gl.feedback")
    win._on_midi(mido.Message("control_change", control=30, value=5))
    win._on_midi(mido.Message("control_change", control=30, value=127))
    assert win.state["gl.feedback"] == 1.0
    assert win.hub.is_mapped("gl.feedback")


def test_randomize_is_tab_scoped(win):
    before = win.state.snapshot()
    win.tabbar.set_index(4)
    win.randomize()
    changed = [k for k in before if win.state[k] != before[k]]
    assert changed and all(k.startswith(("sf.", "sl.", "dist.", "pm.", "gl.", "audio.")) for k in changed)


def test_copy_paste_layer(win):
    win.tabbar.set_index(1)
    win.select_layer(0)
    win.state.set("layer1.hue", 0.33)
    win.copy_patch()
    clip = json.loads(QGuiApplication.clipboard().text())
    assert clip["layer"] == 1
    win.select_layer(3)
    win.paste_patch()
    assert win.state["layer4.hue"] == pytest.approx(0.33)


def test_color_mode_relabels(win):
    win.state.set("synth.color", 1)
    assert [s.label for s in win.synth_header.base_sliders] == ["BR", "BG", "BB"]
    win.state.set("synth.color", 0)
    assert win.synth_tab.columns[0].route[0].label == "H"


def test_settings_dialog(win):
    win.open_settings()
    d = win.settings_dialog
    assert d.isVisible()
    from bummyscope.midi import MidiKey
    win.mapper.map[MidiKey("cc", 0, 9)] = "osc1.xfreq"
    win.mapper._changed()
    assert d.table.rowCount() == 1
    d.res_combo.setCurrentIndex(0)
    assert win.state["setup.res"] == 0
    d.close()


def test_output_window_toggle(win):
    before = win.output.isVisible()
    win.toggle_output()
    assert win.output.isVisible() != before
    win.toggle_output()
    assert win.output.isVisible() == before


def test_no_preview_in_control_window(win):
    from bummyscope.ui.glview import GLView
    assert win.findChildren(GLView) == []          # only the output window renders
    assert len(win.strip.thumbs) == 5


def test_output_window_opens_at_launch(win, app):
    from PySide6.QtTest import QTest
    QTest.qWait(20)
    assert win.output.isVisible()


def test_no_emoji_in_ui(win):
    from PySide6.QtWidgets import QAbstractButton, QLabel
    texts = [w.text() for w in win.root.findChildren(QAbstractButton)] + [w.text() for w in win.root.findChildren(QLabel)]
    assert all(all(ord(ch) < 0x2190 for ch in t) for t in texts)


def test_synth_thumbs_are_patch_slots(win):
    win.tabbar.set_index(0)
    win.state.set("synth.fade", 0)
    assert len(win.strip.thumbs) == 5
    win.strip.thumbs[2].clicked.emit(2)
    assert win.engine.bank.current == 2 and win.strip.thumbs[2].selected
    assert win.state["synth.color"] == 1  # demo slot 3 is RGB
    assert win.source_tab.layer == 0      # did not change layers


def test_source_thumbs_are_layers(win):
    win.tabbar.set_index(1)
    win.strip.thumbs[4].clicked.emit(4)
    assert win.source_tab.layer == 4 and win.engine.bank.current == 0


def test_arm_to_audio_badge(win):
    win.hub.arm("osc2.v", "r")
    assert win.engine.audio_arms.arms["osc2.v"] == "r"
    assert "R" in win.hub.badge("osc2.v")
    win.hub.arm("osc2.v", None)
    assert "osc2.v" not in win.engine.audio_arms.arms


def test_five_tabs_like_the_original(win):
    assert win.tabbar.names == ["Synthesizer", "Source", "Arabesque", "Figure", "Extra"]


def test_arabesque_parts_retarget(win):
    win.tabbar.set_index(2)
    win.strip.thumbs[3].clicked.emit(3)
    assert win.ar_tab.part == 3 and win.strip.thumbs[3].selected
    w = [b for b in win.ar_tab.bound if b.pid.endswith(".depth")][0]
    assert w.pid == "ar4.depth"
    win.state.set("ar4.online", 1)
    for _ in range(2):
        win.driver.tick()
    win._update_thumbs(force=True)
    assert win.strip.thumbs[3].image is not None


def test_figure_parts_and_snatch(win):
    import numpy as np
    win.tabbar.set_index(3)
    win.strip.thumbs[2].clicked.emit(2)
    assert win.fig_tab.part == 2 and win.fig_tab.editor.model is win.engine.renderer.figures[2]
    frame = np.zeros((48, 64, 3), np.uint8)
    frame[:] = (0, 0, 255)  # BGR red
    win.snatch_to_figure(frame)
    fig = win.engine.renderer.figures[2]
    assert tuple(fig.frame[0, 0]) == (255, 0, 0)


def test_copy_paste_between_arabesque_parts(win):
    win.tabbar.set_index(2)
    win.ar_tab.select_part(0)
    win.state.set("ar1.order", 9)
    win.copy_patch()
    win.ar_tab.select_part(4)
    win.paste_patch()
    assert win.state["ar5.order"] == 9


def test_patch_export_includes_figures(win):
    data = json.loads(win.patch_json())
    assert len(data["figures"]) == 5 and len(data["patch_bank"]["slots"]) == 5


def test_panel_keeps_theme_inside_scaled_view(win):
    from PySide6.QtWidgets import QPushButton
    btn = [b for b in win.root.findChildren(QPushButton) if b.text() == "Settings"][0]
    # styled via the panel's stylesheet, not the native platform look
    assert "QPushButton" in win.root.styleSheet()
    assert btn.palette() is not None


@pytest.mark.parametrize("size", [(900, 560), (1280, 800), (2400, 700), (700, 1100)])
def test_panel_scales_to_any_window(win, size):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QWidget
    win.show()
    win.resize(*size)
    QTest.qWait(50)
    v = win.view
    s = v.scale_factor
    # the scaled panel fills the window exactly (no clipping, no empty bars)
    assert abs(win.root.width() * s - v.viewport().width()) <= 2
    assert abs(win.root.height() * s - v.viewport().height()) <= 2
    for i in range(5):
        win.tabbar.set_index(i)
        QTest.qWait(10)
        bad = [type(c).__name__ for c in win.root.findChildren(QWidget) if c.isVisible()
               and c.minimumSizeHint().isValid()
               and (c.width() < c.minimumSizeHint().width() - 1 or c.height() < c.minimumSizeHint().height() - 1)]
        assert bad == [], (size, i, bad)


def test_layer_online_toggle_hides_without_unloading(win, tmp_path):
    import numpy as np
    eng = win.engine
    img = tmp_path / "red.png"
    import cv2
    cv2.imwrite(str(img), np.full((48, 64, 3), (0, 0, 255), np.uint8))
    assert eng.open_file(1, str(img))
    assert win.state["layer2.online"] == 1
    win.driver.tick()
    assert eng.renderer.layer_on[1]
    win.state.set("layer2.online", 0)
    win.driver.tick()
    assert eng.sources[1].kind == "image"          # still loaded
    win.tabbar.set_index(1)
    win._update_thumbs(force=True)
    assert win.strip.thumbs[1].off
    win.state.set("layer2.online", 1)
    win._update_thumbs(force=True)
    assert not win.strip.thumbs[1].off


def test_key_color_widget_follows_layer_and_hsv(win):
    import colorsys
    kc = win.source_tab.key_color
    win.select_layer(3)
    assert kc.pid == "layer4.key_h"
    win.state.update({"layer4.key_h": 0.0, "layer4.key_s": 1.0, "layer4.key_v": 1.0})
    assert kc.key_rgb() == (255, 0, 0)


def test_pick_key_color_from_frame(win, monkeypatch):
    import numpy as np
    from bummyscope.ui import keypicker
    frame = np.zeros((40, 60, 3), np.uint8)
    frame[:, 30:] = (0, 255, 0)          # right half green (BGR)
    src = win.engine.sources[0]
    src._publish(frame)
    win.select_layer(0)
    win.state.set("layer1.key_mode", 0)

    class FakeDialog:
        def __init__(self, f, layer, parent=None):
            # simulate a click on the green half
            self.color = keypicker.sample_color(f, 45, 20)

        def exec(self):
            return True

    monkeypatch.setattr("bummyscope.ui.source_tab.PickKeyDialog", FakeDialog)
    win.source_tab.pick_key_color()
    assert win.state["layer1.key_mode"] == 2                     # keying switched on (Chroma)
    assert abs(win.state["layer1.key_h"] - 1 / 3) < 0.01          # green hue
    assert win.state["layer1.key_s"] > 0.99 and win.state["layer1.key_v"] > 0.99


def test_sample_color_averages_patch():
    import numpy as np
    from bummyscope.ui.keypicker import sample_color
    f = np.zeros((10, 10, 3), np.uint8)
    f[5, 5] = (255, 255, 255)            # one hot pixel in a 5x5 patch
    assert sample_color(f, 5, 5) == (10, 10, 10)


def test_frame_view_maps_clicks_to_pixels(app):
    import numpy as np
    from PySide6.QtCore import QPointF
    from bummyscope.ui.keypicker import FrameView
    v = FrameView(np.zeros((100, 200, 3), np.uint8))
    v.resize(400, 400)                   # letterboxed: 400x200 image area, 100px bars
    assert v.to_frame(QPointF(0, 50)) is None
    assert v.to_frame(QPointF(200, 200)) == (100, 50)
    assert v.to_frame(QPointF(399, 299)) == (199, 99)


def test_selftest_passes():
    from bummyscope.app import selftest
    assert selftest() == 0
