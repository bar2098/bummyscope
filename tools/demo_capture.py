"""Headed demo: camera/capture card 0 on layer 1, keyed over the synth. python tools/demo_capture.py OUT_DIR"""
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QSurfaceFormat
from PySide6.QtWidgets import QApplication

from bummyscope.ui.glview import gl_format
from bummyscope.ui.main_window import MainWindow

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
QSurfaceFormat.setDefaultFormat(gl_format())
QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
app = QApplication([])
w = MainWindow(restore=False)
w.show()
w.tabbar.set_index(1)
ok = w.engine.open_capture(0, 0)
print("capture opened:", ok, w.engine.sources[0].error)
w.state.update({"layer1.key_mode": 1, "layer1.key_thresh": 0.35, "layer1.key_soft": 0.15,
                "layer1.blend": 7, "layer1.hue": 0.1, "layer1.sat": 1.4,
                "gl.feedback": 0.6, "gl.zoom": 0.3, "sl.mode": 1, "sl.amount": 160, "gl.barrel": 0.4})
w.toggle_output()
def shoot():
    w.grab().save(str(out / "demo_source.png"))
    w.output.grab().save(str(out / "demo_output.png"))
QTimer.singleShot(3500, shoot)
QTimer.singleShot(4000, w.close)
QTimer.singleShot(4200, app.quit)
app.exec()
print("fps", round(w.engine.fps, 1))
