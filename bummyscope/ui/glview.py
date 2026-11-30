"""Qt <-> GL glue.

The engine renders in its own offscreen GL context (so it keeps running even
if the preview is hidden or the output window is fullscreen on another
screen).  All contexts are in one share group (Qt.AA_ShareOpenGLContexts), so
the preview and output widgets can sample the engine's output texture
directly with zero copies.
"""
from __future__ import annotations

import sys
import time

import moderngl
from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QOffscreenSurface, QOpenGLContext, QSurfaceFormat
from PySide6.QtOpenGLWidgets import QOpenGLWidget

from ..engine import Engine
from ..renderer import SHADER_DIR


def gl_format() -> QSurfaceFormat:
    """Request a core profile. macOS caps at 4.1; Linux drivers give >= 3.3."""
    f = QSurfaceFormat()
    f.setRenderableType(QSurfaceFormat.OpenGL)
    f.setProfile(QSurfaceFormat.CoreProfile)
    if sys.platform == "darwin":
        f.setVersion(4, 1)
    else:
        f.setVersion(3, 3)
    f.setSwapInterval(1)   # vsync on the visible windows
    f.setDepthBufferSize(0)
    return f


class EngineDriver(QObject):
    frame_ready = Signal()

    def __init__(self, state, parent=None):
        super().__init__(parent)
        self.surface = QOffscreenSurface()
        self.surface.setFormat(gl_format())
        self.surface.create()
        self.glctx = QOpenGLContext()
        self.glctx.setFormat(gl_format())
        self.glctx.setShareContext(QOpenGLContext.globalShareContext())
        if not self.glctx.create():
            raise RuntimeError("Could not create OpenGL 3.3+ core context")
        self.glctx.makeCurrent(self.surface)
        self.ctx = moderngl.create_context()
        f = self.glctx.functions()
        self._gl_info = f"{f.glGetString(0x1F01)} | GL {f.glGetString(0x1F02)}"  # RENDERER, VERSION
        self.engine = Engine(self.ctx, state)
        self.glctx.doneCurrent()
        self.output_glo = 0
        self.output_size = (1, 1)
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.render_ms = 0.0

    @property
    def renderer_info(self) -> str:
        return self._gl_info

    def start(self, fps=60):
        self.timer.start(int(1000 / fps))

    def tick(self):
        t0 = time.perf_counter()
        self.glctx.makeCurrent(self.surface)
        tex = self.engine.tick()
        self.ctx.finish()  # make the texture complete before other contexts sample it
        self.output_glo = tex.glo
        self.output_size = tex.size
        self.glctx.doneCurrent()
        self.render_ms += ((time.perf_counter() - t0) * 1000 - self.render_ms) * 0.1
        self.frame_ready.emit()

    def run_in_context(self, fn):
        self.glctx.makeCurrent(self.surface)
        try:
            return fn()
        finally:
            self.glctx.doneCurrent()

    def shutdown(self):
        self.timer.stop()
        self.engine.shutdown()


_BLIT_FRAG = """
uniform sampler2D u_tex;
uniform vec2 u_scale;
uniform float u_border;
void main() {
    vec2 st = (uv - 0.5) / u_scale + 0.5;
    if (any(lessThan(st, vec2(0.0))) || any(greaterThan(st, vec2(1.0)))) fragColor = vec4(0, 0, 0, 1);
    else fragColor = vec4(texture(u_tex, st).rgb, 1.0);
}
"""


class GLView(QOpenGLWidget):
    """Displays the engine's output texture, letterboxed."""

    def __init__(self, driver: EngineDriver, parent=None):
        super().__init__(parent)
        self.driver = driver
        self.ctx = None
        self._tex = None
        self._glo = 0
        driver.frame_ready.connect(self.update)

    def initializeGL(self):
        self.ctx = moderngl.create_context()
        vert = (SHADER_DIR / "fullscreen.vert").read_text()
        frag = "#version 330 core\nin vec2 uv;\nout vec4 fragColor;\n" + _BLIT_FRAG
        self.prog = self.ctx.program(vertex_shader=vert, fragment_shader=frag)
        self.vao = self.ctx.vertex_array(self.prog, [])

    def paintGL(self):
        if self.ctx is None:
            return
        dpr = self.devicePixelRatioF()
        w, h = int(self.width() * dpr), int(self.height() * dpr)
        fbo = self.ctx.detect_framebuffer(self.defaultFramebufferObject())
        fbo.use()
        self.ctx.viewport = (0, 0, w, h)
        self.ctx.clear(0, 0, 0, 1)
        glo = self.driver.output_glo
        if not glo:
            return
        key = (glo, self.driver.output_size)
        if key != self._glo:
            self._tex = self.ctx.external_texture(glo, self.driver.output_size, 4, 0, "f1")
            self._tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
            self._glo = key
        tw, th = self.driver.output_size
        sa, va = tw / th, w / max(h, 1)
        self.prog["u_scale"].value = (sa / va, 1.0) if sa < va else (1.0, va / sa)
        self._tex.use(0)
        self.prog["u_tex"].value = 0
        self.vao.render(moderngl.TRIANGLES, vertices=3)
