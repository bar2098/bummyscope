"""Launch the real app (headed), cycle through tabs and save screenshots. Usage:
    python tools/screenshot.py OUT_DIR [--keep]
"""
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
steps = [lambda: w.select_patch(1)]
w.state.update({"ar1.online": 1, "ar2.online": 1, "ar2.form": 3, "fig1.online": 1, "fig1.mode": 2})
for i, name in enumerate(["synth", "source", "arabesque", "figure", "extra"]):
    steps.append((lambda i=i: w.tabbar.set_index(i)))
    steps.append((lambda name=name: (w.grab().save(str(out / f"{name}.png")),
                                     w.output.isVisible() and w.output.grab().save(str(out / f"output_{name}.png")))))
if "--keep" not in sys.argv:
    steps.append(lambda: w.close())
    steps.append(lambda: app.quit())
def run(k=0):
    if k < len(steps):
        steps[k]()
        QTimer.singleShot(1500, lambda: run(k + 1))
QTimer.singleShot(1500, run)
app.exec()
print("fps", round(w.engine.fps, 1), "render ms", round(w.driver.render_ms, 2))
