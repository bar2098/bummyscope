"""Resize the real window to many sizes, grab every tab, and report layout problems.

    python tools/resize_check.py OUT_DIR
Writes <tab>_<w>x<h>.png and prints, per size, the achieved window size and how
many visible widgets are squeezed below their minimum size hint.
"""
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QSurfaceFormat
from PySide6.QtWidgets import QApplication, QWidget

from bummyscope.ui.glview import gl_format
from bummyscope.ui.main_window import MainWindow

SIZES = [(900, 560), (1100, 700), (1280, 800), (1512, 945), (1920, 1080), (2560, 1440), (1000, 1300), (2400, 700)]
TABS = ["synth", "source", "arabesque", "figure", "extra"]

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
QSurfaceFormat.setDefaultFormat(gl_format())
QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
app = QApplication([])
w = MainWindow(restore=False)
w.show()


def squeezed(root):
    bad = []
    for c in root.findChildren(QWidget):
        if not c.isVisible():
            continue
        m = c.minimumSizeHint()
        if m.isValid() and (c.width() < m.width() - 1 or c.height() < m.height() - 1):
            bad.append(type(c).__name__)
    return bad


jobs = [(s, i) for s in SIZES for i in range(len(TABS))]


def step(k=0):
    if k >= len(jobs):
        w.close()
        app.quit()
        return
    (sw, sh), ti = jobs[k]
    w.resize(sw, sh)
    w.tabbar.set_index(ti)

    def grab():
        w.grab().save(str(out / f"{TABS[ti]}_{sw}x{sh}.png"))
        bad = squeezed(w.root)
        print(f"{TABS[ti]:10s} asked {sw}x{sh} got {w.width()}x{w.height()} "
              f"scale={w.view.scale_factor:.2f} squeezed={len(bad)} {sorted(set(bad))[:4]}")
        step(k + 1)
    QTimer.singleShot(250, grab)


QTimer.singleShot(500, step)
app.exec()
