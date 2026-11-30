import numpy as np
import pytest

from bummyscope.ui import bitmap_editor as be


def blank(w=16, h=16):
    return np.zeros((h, w, 3), np.uint8)


RED = (255, 0, 0)


# ---------------------------------------------------------------- pure functions
def test_line_endpoints_and_continuity():
    img = blank()
    be.draw_line(img, (1, 2), (12, 9), RED)
    pts = be.line_points((1, 2), (12, 9))
    assert pts[0] == (1, 2) and pts[-1] == (12, 9)
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        assert max(abs(ax - bx), abs(ay - by)) == 1  # 8-connected, no gaps
    assert all(tuple(img[y, x]) == RED for x, y in pts)


def test_line_clips_outside():
    img = blank()
    be.draw_line(img, (-5, -5), (20, 20), RED)
    assert tuple(img[0, 0]) == RED and tuple(img[15, 15]) == RED


def test_rect_outline_only():
    img = blank()
    be.draw_rect(img, (10, 12), (2, 3), RED)
    lit = np.all(img == RED, axis=2)
    assert lit[3, 2:11].all() and lit[12, 2:11].all() and lit[3:13, 2].all() and lit[3:13, 10].all()
    assert not lit[4:12, 3:10].any()  # hollow
    assert lit.sum() == 2 * 9 + 2 * 8


def test_circle_symmetric():
    img = blank(21, 21)
    be.draw_circle(img, (10, 10), 7, RED)
    lit = np.all(img == RED, axis=2)
    assert lit.any()
    assert np.array_equal(lit, lit[::-1, :]) and np.array_equal(lit, lit[:, ::-1]) and np.array_equal(lit, lit.T)
    assert lit[10, 17] and lit[3, 10] and not lit[10, 10]


def test_flood_fill_bounded_by_border():
    img = blank()
    be.draw_rect(img, (3, 3), (10, 10), RED)
    be.flood_fill(img, 5, 5, (0, 255, 0))
    green = np.all(img == (0, 255, 0), axis=2)
    assert green[4:10, 4:10].all() and green.sum() == 36
    assert not green[0, 0] and tuple(img[3, 3]) == RED


def test_flood_fill_same_color_noop():
    img = blank()
    be.flood_fill(img, 0, 0, (0, 0, 0))
    assert not img.any()


def test_smear_moves_color():
    img = blank()
    img[5, 2] = (200, 200, 200)
    be.smear(img, (2, 5), (6, 5))
    assert img[5, 3, 0] > 0 and img[5, 3, 0] == 100
    assert img[5, 6, 0] > 0  # color carried to the end, decaying
    assert img[5, 6, 0] < img[5, 3, 0]


def test_airbrush_deterministic_and_in_bounds():
    a, b = blank(), blank()
    n1 = be.airbrush(a, (0, 0), RED, np.random.default_rng(7), n=50, sigma=3.0)
    n2 = be.airbrush(b, (0, 0), RED, np.random.default_rng(7), n=50, sigma=3.0)
    assert np.array_equal(a, b) and n1 == n2
    assert 0 < n1 < 50  # some fell outside the top-left corner and were dropped


def test_to_grey():
    assert be.to_grey((255, 0, 0)) == (76, 76, 76)


# ---------------------------------------------------------------- widget
@pytest.fixture
def editor():
    from PySide6.QtWidgets import QApplication
    from bummyscope.figure import FigureModel
    app = QApplication.instance() or QApplication([])
    m = FigureModel()
    for f in m.frames:
        f[:] = 0
    ed = be.BitmapEditor(m)
    ed.resize(420, 480)
    ed.show()
    from PySide6.QtTest import QTest
    QTest.qWaitForWindowExposed(ed)
    yield ed
    ed.close()


def click(ed, x, y):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    QTest.mouseClick(ed.canvas, Qt.LeftButton, pos=ed.cell_rect(x, y).center().toPoint())


def drag(ed, a, b):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    pa = ed.cell_rect(*a).center().toPoint()
    pb = ed.cell_rect(*b).center().toPoint()
    QTest.mousePress(ed.canvas, Qt.LeftButton, pos=pa)
    QTest.mouseMove(ed.canvas, pb)
    QTest.mouseRelease(ed.canvas, Qt.LeftButton, pos=pb)


def test_cell_mapping_roundtrip(editor):
    for x, y in ((0, 0), (31, 31), (5, 17)):
        assert editor.cell_at(editor.cell_rect(x, y).center()) == (x, y)
    from PySide6.QtCore import QPointF
    assert editor.cell_at(QPointF(-10, -10)) is None


def test_put_and_pick(editor):
    seen = []
    editor.edited.connect(lambda: seen.append(1))
    v0 = editor.model.version
    editor.set_color((10, 200, 30))
    click(editor, 4, 6)
    assert tuple(editor.model.frame[6, 4]) == (10, 200, 30)
    assert seen and editor.model.version > v0
    editor.set_color((0, 0, 0))
    editor.set_mode("pick")
    click(editor, 4, 6)
    assert editor.color == (10, 200, 30)
    assert editor.mode_btn.text() == "P"


def test_fill_and_line(editor):
    editor.set_color((255, 255, 0))
    editor.set_mode("fill")
    click(editor, 0, 0)
    assert np.all(editor.model.frame == (255, 255, 0))
    editor.set_color((0, 0, 255))
    editor.set_mode("line")
    drag(editor, (2, 2), (10, 2))
    assert np.all(editor.model.frame[2, 2:11] == (0, 0, 255))
    assert editor.canvas.preview is None


def test_bw_mode_paints_grey(editor):
    editor.set_color((255, 0, 0))
    editor.rgb_btn.setChecked(True)
    assert editor.bw and editor.rgb_btn.text() == "BW"
    click(editor, 1, 1)
    assert tuple(editor.model.frame[1, 1]) == (76, 76, 76)


def test_frames_navigation(editor):
    m = editor.model
    n = len(m.frames)
    editor.next_btn.click()
    assert m.current == 1 and editor.counter.text() == f"2 / {n}"
    editor.longer_btn.click()
    assert len(m.frames) == n + 1 and m.current == 2
    editor.shorter_btn.click()
    assert len(m.frames) == n and m.current == 2
    for _ in range(3):
        editor.prev_btn.click()
    assert m.current == n - 1  # wraps around


def test_alpha_pick(editor):
    editor.model.frame[3, 3] = (9, 8, 7)
    editor.alpha_swatch.clicked.emit()
    assert editor.mode == "alpha"
    click(editor, 3, 3)
    assert editor.model.alpha_color == (9, 8, 7)
    assert editor.alpha_swatch.color == (9, 8, 7)


def test_undo(editor):
    editor.set_color((1, 2, 3))
    click(editor, 5, 5)
    click(editor, 6, 6)
    editor.undo()
    assert tuple(editor.model.frame[6, 6]) == (0, 0, 0) and tuple(editor.model.frame[5, 5]) == (1, 2, 3)
    editor.undo()
    assert tuple(editor.model.frame[5, 5]) == (0, 0, 0)


def test_copy_paste_reset(editor):
    editor.model.frame[0, 0] = (50, 50, 50)
    editor.copy_btn.click()
    editor.next_btn.click()
    editor.paste_btn.double_clicked.emit()
    assert tuple(editor.model.frame[0, 0]) == (50, 50, 50)
    editor.model.alpha_color = (5, 5, 5)
    editor.reset_btn.double_clicked.emit()
    assert np.all(editor.model.frame == 5)


def test_render_text(editor):
    from PySide6.QtGui import QFont
    img = np.zeros((32, 32, 3), np.uint8)
    f = QFont()
    f.setPixelSize(12)
    be.render_text(img, "Hi", f, 2, 2, (255, 255, 255), (0, 0, 9))
    assert np.all(img == 255, axis=2).sum() > 5
    assert (img == (0, 0, 9)).all(axis=2).sum() > 5  # box filled with alpha color


def test_no_emoji(editor):
    from PySide6.QtWidgets import QAbstractButton, QLabel
    texts = [w.text() for w in editor.findChildren(QAbstractButton)] + [w.text() for w in editor.findChildren(QLabel)]
    texts += [a.text() for a in editor.mode_btn.menu().actions()]
    assert all(ord(ch) < 0x2190 for t in texts for ch in t)


def test_set_model_switches_figure(qapp_fixture=None):
    from PySide6.QtWidgets import QApplication
    from bummyscope.figure import FigureModel
    from bummyscope.ui.bitmap_editor import BitmapEditor
    QApplication.instance() or QApplication([])
    a, b = FigureModel(), FigureModel()
    b.frames = [b.frames[0].copy()]
    ed = BitmapEditor(a)
    ed.set_model(b)
    assert ed.model is b and ed.counter.text() == "1 / 1"
    ed.copy_btn.click()
    assert b.clipboard is not None and a.clipboard is None
