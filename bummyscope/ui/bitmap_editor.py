"""Figure bitmap editor: zoomed pixel canvas with paint tools and frame controls.

Drawing operations are plain functions on numpy RGB arrays (top row first) so
they can be tested without Qt. The widget wires them to the mouse.
"""
from __future__ import annotations

from collections import deque

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (QColorDialog, QDialog, QDialogButtonBox, QFontComboBox, QFormLayout,
                               QHBoxLayout, QLabel, QMenu, QPushButton, QSizePolicy, QSpinBox,
                               QTextEdit, QToolButton, QVBoxLayout, QWidget)

from ..figure import FigureModel
from .widgets import BORDER_HI, BOX, font

MODES = [
    ("put", ".", "Put Color"),
    ("pick", "P", "Pick Color"),
    ("fill", "F", "Fill Area"),
    ("line", "L", "Draw Line"),
    ("rect", "R", "Draw Rectangle"),
    ("circle", "C", "Draw Circle"),
    ("smear", "S", "Smear Area"),
    ("airbrush", "B", "Airbrush"),
    ("alpha", "A", "Pick Alpha"),
]
SYMBOL = {k: s for k, s, _ in MODES}
UNDO_DEPTH = 20


# ---------------------------------------------------------------- pure drawing functions
def _inside(img, x, y) -> bool:
    return 0 <= x < img.shape[1] and 0 <= y < img.shape[0]


def put_pixel(img: np.ndarray, x: int, y: int, color) -> None:
    if _inside(img, x, y):
        img[y, x] = color


def line_points(p0, p1) -> list[tuple[int, int]]:
    """Bresenham line from p0 to p1 inclusive."""
    x0, y0 = int(p0[0]), int(p0[1])
    x1, y1 = int(p1[0]), int(p1[1])
    dx, dy = abs(x1 - x0), -abs(y1 - y0)
    sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
    err = dx + dy
    pts = []
    while True:
        pts.append((x0, y0))
        if x0 == x1 and y0 == y1:
            return pts
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy


def draw_line(img: np.ndarray, p0, p1, color) -> None:
    for x, y in line_points(p0, p1):
        put_pixel(img, x, y, color)


def draw_rect(img: np.ndarray, p0, p1, color) -> None:
    """Outline rectangle with corners p0, p1 (inclusive)."""
    x0, x1 = sorted((int(p0[0]), int(p1[0])))
    y0, y1 = sorted((int(p0[1]), int(p1[1])))
    draw_line(img, (x0, y0), (x1, y0), color)
    draw_line(img, (x0, y1), (x1, y1), color)
    draw_line(img, (x0, y0), (x0, y1), color)
    draw_line(img, (x1, y0), (x1, y1), color)


def draw_circle(img: np.ndarray, center, radius: int, color) -> None:
    """Midpoint circle outline (8-way symmetric)."""
    cx, cy, r = int(center[0]), int(center[1]), int(round(radius))
    if r <= 0:
        put_pixel(img, cx, cy, color)
        return
    x, y, d = r, 0, 1 - r
    while x >= y:
        for px, py in ((x, y), (y, x), (-y, x), (-x, y), (-x, -y), (-y, -x), (y, -x), (x, -y)):
            put_pixel(img, cx + px, cy + py, color)
        y += 1
        if d < 0:
            d += 2 * y + 1
        else:
            x -= 1
            d += 2 * (y - x) + 1


def flood_fill(img: np.ndarray, x: int, y: int, color) -> None:
    """4-connected fill of the region sharing the color at (x, y)."""
    if not _inside(img, x, y):
        return
    target = img[y, x].copy()
    color = np.asarray(color, np.uint8)
    if np.array_equal(target, color):
        return
    h, w = img.shape[:2]
    match = np.all(img == target, axis=2)
    stack = [(x, y)]
    while stack:
        px, py = stack.pop()
        if not (0 <= px < w and 0 <= py < h) or not match[py, px]:
            continue
        # scan the run left/right, then queue the rows above and below
        lx = px
        while lx > 0 and match[py, lx - 1]:
            lx -= 1
        rx = px
        while rx < w - 1 and match[py, rx + 1]:
            rx += 1
        img[py, lx:rx + 1] = color
        match[py, lx:rx + 1] = False
        for ny in (py - 1, py + 1):
            if 0 <= ny < h:
                for nx in range(lx, rx + 1):
                    if match[ny, nx]:
                        stack.append((nx, ny))


def smear(img: np.ndarray, src, dst, amount: float = 0.5) -> None:
    """Drag color along a path: each cell on src->dst is blended with the cell before it."""
    pts = line_points(src, dst)
    for (ax, ay), (bx, by) in zip(pts[:-1], pts[1:]):
        if _inside(img, ax, ay) and _inside(img, bx, by):
            a = img[ay, ax].astype(np.float32)
            b = img[by, bx].astype(np.float32)
            img[by, bx] = np.clip(b + (a - b) * amount + 0.5, 0, 255).astype(np.uint8)


def airbrush(img: np.ndarray, center, color, rng: np.random.Generator, n: int = 8, sigma: float = 2.0) -> int:
    """Spray n pixels with a gaussian spread around center. Returns pixels actually drawn."""
    pts = rng.normal(0.0, sigma, size=(n, 2)) + np.asarray(center, np.float64)
    drawn = 0
    for x, y in np.round(pts).astype(int):
        if _inside(img, x, y):
            img[y, x] = color
            drawn += 1
    return drawn


def to_grey(color) -> tuple[int, int, int]:
    r, g, b = color
    l = int(round(0.299 * r + 0.587 * g + 0.114 * b))
    return (l, l, l)


# ---------------------------------------------------------------- widgets
class Swatch(QWidget):
    clicked = Signal()

    def __init__(self, color=(255, 255, 255), size=28, parent=None):
        super().__init__(parent)
        self.color = tuple(color)
        self.setFixedSize(size, size)
        self.setCursor(Qt.PointingHandCursor)

    def set_color(self, c):
        self.color = tuple(int(v) for v in c)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(BORDER_HI, 1.5))
        p.setBrush(QColor(*self.color))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 3, 3)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit()


class DoubleButton(QPushButton):
    """Button that acts on double-click (used for Paste / Reset so they are not hit by accident)."""
    double_clicked = Signal()

    def mouseDoubleClickEvent(self, e):
        self.double_clicked.emit()


class TextDialog(QDialog):
    def __init__(self, size, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Text Render")
        lay = QVBoxLayout(self)
        self.text = QTextEdit()
        self.text.setPlaceholderText("Text")
        self.text.setMaximumHeight(80)
        lay.addWidget(self.text)
        form = QFormLayout()
        self.font_box = QFontComboBox()
        self.size_spin = QSpinBox()
        self.size_spin.setRange(4, 128)
        self.size_spin.setValue(10)
        self.x_spin = QSpinBox()
        self.x_spin.setRange(-size[0], size[0])
        self.y_spin = QSpinBox()
        self.y_spin.setRange(-size[1], size[1])
        form.addRow("Font", self.font_box)
        form.addRow("Size", self.size_spin)
        form.addRow("X", self.x_spin)
        form.addRow("Y", self.y_spin)
        lay.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def params(self):
        f = QFont(self.font_box.currentFont())
        f.setPixelSize(self.size_spin.value())
        return self.text.toPlainText(), f, self.x_spin.value(), self.y_spin.value()


def render_text(img: np.ndarray, text: str, qfont: QFont, x: int, y: int, color, bg) -> None:
    """Render text into img at (x, y) (top-left). The text box is filled with bg (alpha color) first."""
    if not text:
        return
    h, w = img.shape[:2]
    qimg = QImage(w, h, QImage.Format_RGB888)
    qimg.fill(QColor(0, 0, 0))
    p = QPainter(qimg)
    p.setFont(qfont)
    p.setRenderHint(QPainter.TextAntialiasing, False)
    rect = p.boundingRect(QRectF(x, y, 10_000, 10_000), Qt.AlignLeft | Qt.AlignTop, text)
    p.setPen(QColor(255, 255, 255))
    p.drawText(rect, Qt.AlignLeft | Qt.AlignTop, text)
    p.end()
    ptr = qimg.constBits()
    mask = np.frombuffer(ptr, np.uint8).reshape(h, qimg.bytesPerLine())[:, : w * 3].reshape(h, w, 3)[:, :, 0] > 127
    x0, y0 = max(0, int(rect.left())), max(0, int(rect.top()))
    x1, y1 = min(w, int(np.ceil(rect.right()))), min(h, int(np.ceil(rect.bottom())))
    if x1 > x0 and y1 > y0:
        img[y0:y1, x0:x1] = bg
    img[mask] = color


class Canvas(QWidget):
    """The zoomed pixel grid. Coordinates for cell_at / cell_rect are in this widget."""

    def __init__(self, editor: "BitmapEditor"):
        super().__init__(editor)
        self.editor = editor
        self.setMinimumSize(240, 240)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)
        self.preview: np.ndarray | None = None

    def geometry_info(self):
        w, h = self.editor.model.size
        zoom = max(1.0, min((self.width() - 8) / w, (self.height() - 8) / h))
        zoom = float(int(zoom))  # integer zoom keeps pixels square and crisp
        ox = (self.width() - w * zoom) / 2
        oy = (self.height() - h * zoom) / 2
        return zoom, ox, oy, w, h

    def cell_at(self, pos: QPointF):
        zoom, ox, oy, w, h = self.geometry_info()
        x = int((pos.x() - ox) // zoom)
        y = int((pos.y() - oy) // zoom)
        if 0 <= x < w and 0 <= y < h:
            return x, y
        return None

    def cell_rect(self, x: int, y: int) -> QRectF:
        zoom, ox, oy, _, _ = self.geometry_info()
        return QRectF(ox + x * zoom, oy + y * zoom, zoom, zoom)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), BOX)
        zoom, ox, oy, w, h = self.geometry_info()
        img = self.preview if self.preview is not None else self.editor.model.frame
        img = np.ascontiguousarray(img)
        qimg = QImage(img.data, w, h, w * 3, QImage.Format_RGB888)
        target = QRectF(ox, oy, w * zoom, h * zoom)
        p.drawImage(target, qimg)
        if zoom >= 6:
            p.setPen(QPen(QColor(0, 0, 0, 70), 1))
            for i in range(w + 1):
                xx = ox + i * zoom
                p.drawLine(QPointF(xx, oy), QPointF(xx, oy + h * zoom))
            for j in range(h + 1):
                yy = oy + j * zoom
                p.drawLine(QPointF(ox, yy), QPointF(ox + w * zoom, yy))
        p.setPen(QPen(BORDER_HI, 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(target)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.editor._press(self.cell_at(e.position()))

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self.editor._drag(self.cell_at(e.position()))

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.editor._release(self.cell_at(e.position()))


class BitmapEditor(QWidget):
    edited = Signal()

    def __init__(self, model: FigureModel, parent=None):
        super().__init__(parent)
        # compact tool buttons so T/C/P/R, < > and Shorter/Longer fit at any scale
        self.setStyleSheet("QPushButton, QToolButton { padding: 2px 5px; min-width: 0px; }")
        self.model = model
        self.mode = "put"
        self.color = (255, 255, 255)
        self.bw = False
        self.undo_stack: deque = deque(maxlen=UNDO_DEPTH)
        self.rng = np.random.default_rng()
        self._start = None       # press cell for line/rect/circle
        self._last = None        # last cell for put/smear
        self._spray_at = None

        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(4)

        top = QHBoxLayout()
        self.mode_btn = QToolButton()
        self.mode_btn.setPopupMode(QToolButton.InstantPopup)
        self.mode_btn.setFixedSize(40, 28)
        self.mode_btn.setFont(font(14, True))
        menu = QMenu(self.mode_btn)
        for key, sym, name in MODES:
            menu.addAction(f"{sym}   {name}", lambda k=key: self.set_mode(k))
        self.mode_btn.setMenu(menu)
        self.mode_btn.setStyleSheet(
            f"QToolButton {{ background:{BOX.name()}; border:1px solid {BORDER_HI.name()}; border-radius:3px; }}"
            "QToolButton::menu-indicator { image: none; }")
        self.mode_label = QLabel()
        self.mode_label.setFont(font(11))
        self.color_swatch = Swatch(self.color)
        self.color_swatch.setToolTip("Current color")
        self.color_swatch.clicked.connect(self.choose_color)
        top.addWidget(self.mode_btn)
        top.addWidget(self.mode_label, 1)
        top.addWidget(self.color_swatch)
        root.addLayout(top)

        self.canvas = Canvas(self)
        root.addWidget(self.canvas, 1)

        tools = QHBoxLayout()
        self.alpha_swatch = Swatch(model.alpha_color)
        self.alpha_swatch.setToolTip("Alpha color (click, then pick a pixel)")
        self.alpha_swatch.clicked.connect(lambda: self.set_mode("alpha"))
        self.text_btn = QPushButton("T")
        self.copy_btn = QPushButton("C")
        self.paste_btn = DoubleButton("P")
        self.reset_btn = DoubleButton("R")
        self.text_btn.setToolTip("Render text")
        self.copy_btn.setToolTip("Copy frame")
        self.paste_btn.setToolTip("Paste frame (double-click)")
        self.reset_btn.setToolTip("Reset frame to alpha color (double-click)")
        for b in (self.text_btn, self.copy_btn, self.paste_btn, self.reset_btn):
            b.setFixedSize(34, 28)
        self.text_btn.clicked.connect(self.text_dialog)
        self.copy_btn.clicked.connect(lambda: self.model.copy_frame())
        self.paste_btn.double_clicked.connect(self.paste)
        self.reset_btn.double_clicked.connect(self.reset)
        self.rgb_btn = QPushButton("RGB")
        self.rgb_btn.setCheckable(True)
        self.rgb_btn.setFixedSize(50, 28)
        self.rgb_btn.toggled.connect(self.set_bw)
        tools.addWidget(self.alpha_swatch)
        tools.addStretch(1)
        for b in (self.text_btn, self.copy_btn, self.paste_btn, self.reset_btn):
            tools.addWidget(b)
        tools.addStretch(1)
        tools.addWidget(self.rgb_btn)
        root.addLayout(tools)

        frames = QHBoxLayout()
        self.prev_btn = QPushButton("<")
        self.next_btn = QPushButton(">")
        self.counter = QLabel()
        self.counter.setAlignment(Qt.AlignCenter)
        self.counter.setFont(font(12, True))
        self.shorter_btn = QPushButton("Shorter")
        self.longer_btn = QPushButton("Longer")
        self.prev_btn.clicked.connect(lambda: self.goto(self.model.current - 1))
        self.next_btn.clicked.connect(lambda: self.goto(self.model.current + 1))
        self.shorter_btn.clicked.connect(self.shorter)
        self.longer_btn.clicked.connect(self.longer)
        for b in (self.prev_btn, self.next_btn):
            b.setFixedWidth(36)
        frames.addWidget(self.prev_btn)
        frames.addWidget(self.counter, 1)
        frames.addWidget(self.next_btn)
        frames.addWidget(self.shorter_btn)
        frames.addWidget(self.longer_btn)
        root.addLayout(frames)

        self.timer = QTimer(self)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self._spray)

        QShortcut(QKeySequence.Undo, self, self.undo)
        self.set_mode("put")
        self.refresh()

    # ---------------------------------------------------------------- public
    def cell_at(self, pos: QPointF):
        """Canvas-widget coordinates -> (x, y) cell, or None if outside the frame."""
        return self.canvas.cell_at(pos)

    def cell_rect(self, x: int, y: int) -> QRectF:
        """Cell -> rectangle in canvas-widget coordinates."""
        return self.canvas.cell_rect(x, y)

    @property
    def paint_color(self):
        return to_grey(self.color) if self.bw else tuple(self.color)

    def set_mode(self, mode: str):
        self.mode = mode
        self.mode_btn.setText(SYMBOL[mode])
        self.mode_label.setText(dict((k, n) for k, _, n in MODES)[mode])

    def set_color(self, c):
        self.color = tuple(int(v) for v in c)
        self.color_swatch.set_color(self.paint_color)

    def set_bw(self, on: bool):
        self.bw = bool(on)
        self.rgb_btn.setText("BW" if self.bw else "RGB")
        if self.rgb_btn.isChecked() != self.bw:
            self.rgb_btn.setChecked(self.bw)
        self.color_swatch.set_color(self.paint_color)

    def choose_color(self):
        c = QColorDialog.getColor(QColor(*self.color), self, "Color")
        if c.isValid():
            self.set_color((c.red(), c.green(), c.blue()))

    def refresh(self):
        self.counter.setText(f"{self.model.current + 1} / {len(self.model.frames)}")
        self.alpha_swatch.set_color(self.model.alpha_color)
        self.color_swatch.set_color(self.paint_color)
        self.canvas.update()

    def set_model(self, model: FigureModel):
        """Show another figure part (the five Figure thumbnails)."""
        self.model = model
        self.undo_stack.clear()
        self.refresh()

    def goto(self, i: int):
        self.model.set_frame(i)
        self.undo_stack.clear()
        self.refresh()
        self.edited.emit()

    def longer(self):
        self.model.longer()
        self.undo_stack.clear()
        self._changed()

    def shorter(self):
        self.model.shorter()
        self.undo_stack.clear()
        self._changed()

    def paste(self):
        self._push_undo()
        self.model.paste_frame()
        self._changed()

    def reset(self):
        self._push_undo()
        self.model.reset_frame()
        self._changed()

    def undo(self):
        if self.undo_stack:
            idx, img = self.undo_stack.pop()
            if idx < len(self.model.frames) and self.model.frames[idx].shape == img.shape:
                self.model.frames[idx] = img
                self.model.current = idx
                self._changed()

    def text_dialog(self):
        d = TextDialog(self.model.size, self)
        if d.exec() == QDialog.Accepted:
            text, f, x, y = d.params()
            self._push_undo()
            render_text(self.model.frame, text, f, x, y, self.paint_color, self.model.alpha_color)
            self._changed()

    # ---------------------------------------------------------------- internals
    def _push_undo(self):
        self.undo_stack.append((self.model.current, self.model.frame.copy()))

    def _changed(self):
        self.model.touch()
        self.refresh()
        self.edited.emit()

    def _press(self, cell):
        if cell is None:
            return
        x, y = cell
        img = self.model.frame
        m = self.mode
        if m == "pick":
            self.set_color(img[y, x])
            return
        if m == "alpha":
            self.model.alpha_color = tuple(int(v) for v in img[y, x])
            self.model.touch()
            self.refresh()
            self.edited.emit()
            return
        self._push_undo()
        if m == "put":
            put_pixel(img, x, y, self.paint_color)
            self._last = cell
            self._changed()
        elif m == "fill":
            flood_fill(img, x, y, self.paint_color)
            self._changed()
        elif m in ("line", "rect", "circle"):
            self._start = cell
            self._update_preview(cell)
        elif m == "smear":
            self._last = cell
        elif m == "airbrush":
            self._spray_at = cell
            self._spray()
            self.timer.start()

    def _drag(self, cell):
        if cell is None:
            return
        m = self.mode
        img = self.model.frame
        if m == "put" and self._last is not None:
            draw_line(img, self._last, cell, self.paint_color)
            self._last = cell
            self._changed()
        elif m in ("line", "rect", "circle") and self._start is not None:
            self._update_preview(cell)
        elif m == "smear" and self._last is not None and cell != self._last:
            smear(img, self._last, cell)
            self._last = cell
            self._changed()
        elif m == "airbrush" and self._spray_at is not None:
            self._spray_at = cell

    def _release(self, cell):
        m = self.mode
        if m in ("line", "rect", "circle") and self._start is not None:
            end = cell if cell is not None else self._start
            self._apply_shape(self.model.frame, self._start, end)
            self.canvas.preview = None
            self._start = None
            self._changed()
        if m == "airbrush":
            self.timer.stop()
            self._spray_at = None
        self._last = None

    def _apply_shape(self, img, start, end):
        if self.mode == "line":
            draw_line(img, start, end, self.paint_color)
        elif self.mode == "rect":
            draw_rect(img, start, end, self.paint_color)
        else:
            r = int(round(np.hypot(end[0] - start[0], end[1] - start[1])))
            draw_circle(img, start, r, self.paint_color)

    def _update_preview(self, cell):
        prev = self.model.frame.copy()
        self._apply_shape(prev, self._start, cell)
        self.canvas.preview = prev
        self.canvas.update()

    def _spray(self):
        if self._spray_at is None:
            return
        airbrush(self.model.frame, self._spray_at, self.paint_color, self.rng, n=8, sigma=2.0)
        self._changed()
