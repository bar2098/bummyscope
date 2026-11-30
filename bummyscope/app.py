"""Entry point:  python -m bummyscope   (add --selftest to check the GPU path headlessly)."""
from __future__ import annotations

import argparse
import sys


def selftest() -> int:
    """Render a few frames offscreen and report the GPU. Useful on a fresh Linux box."""
    import moderngl
    from .engine import Engine

    from .patches import PRESETS

    ctx = moderngl.create_standalone_context(require=330)
    eng = Engine(ctx)
    eng.state.update(PRESETS[1])  # the init patch is black by design; render a demo patch
    for i in range(30):
        eng.tick(i / 30)
    img = eng.renderer.read_output()
    renderer = ctx.info["GL_RENDERER"]
    print(f"GL renderer : {renderer}")
    print(f"GL version  : {ctx.info['GL_VERSION']}")
    print(f"Output      : {img.shape[1]}x{img.shape[0]}  mean={img.mean():.1f}")
    if any(s in renderer.lower() for s in ("llvmpipe", "softpipe", "swrast")):
        print("WARNING: software rendering - install your GPU's GL driver for hardware acceleration")
    return 0 if img.mean() > 1 else 1


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bummyscope")
    ap.add_argument("--selftest", action="store_true", help="headless GPU check and exit")
    ap.add_argument("--fresh", action="store_true", help="ignore the saved session")
    ap.add_argument("--fullscreen", action="store_true", help="start with fullscreen output")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QSurfaceFormat
    from PySide6.QtWidgets import QApplication

    from .ui.glview import gl_format
    from .ui.main_window import MainWindow

    QSurfaceFormat.setDefaultFormat(gl_format())
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Bummyscope")
    w = MainWindow(restore=not args.fresh)
    w.show()
    if args.fullscreen:
        w.fullscreen_output(None)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
