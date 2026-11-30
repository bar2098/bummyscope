"""Figure (sprite) data: animation frames, alpha color, load/save.

A figure is a short animation of small RGB pixel frames. One color (the alpha
color) is treated as transparent when drawn. Frames come from GIF/image
import, the bitmap editor, or "Snatch Frame to Figure" on the Source tab.
"""
from __future__ import annotations

import base64
import json

import cv2
import numpy as np

DEFAULT_SIZE = 32
MAX_SIZE = 128
MAX_FRAMES = 256


def _blank(w=DEFAULT_SIZE, h=DEFAULT_SIZE, color=(0, 0, 0)) -> np.ndarray:
    f = np.zeros((h, w, 3), np.uint8)
    f[:] = color
    return f


def default_frames() -> list[np.ndarray]:
    """A little pulsing diamond so a fresh figure shows something."""
    frames = []
    for k in range(4):
        f = _blank()
        c = DEFAULT_SIZE // 2
        r = 6 + k * 2
        for y in range(DEFAULT_SIZE):
            for x in range(DEFAULT_SIZE):
                d = abs(x - c + 0.5) + abs(y - c + 0.5)
                if d < r:
                    f[y, x] = (255, 60 + 40 * k, 200) if d > r - 3 else (60, 200, 255)
        frames.append(f)
    return frames


class FigureModel:
    """Frames are RGB uint8 (h, w, 3), top row first. All frames share one size."""

    def __init__(self):
        self.frames: list[np.ndarray] = default_frames()
        self.current = 0
        self.alpha_color = (0, 0, 0)
        self.version = 0          # bumped on every edit so the renderer re-uploads
        self.clipboard: np.ndarray | None = None

    # ---------------------------------------------------------------- basics
    @property
    def size(self) -> tuple[int, int]:
        h, w = self.frames[0].shape[:2]
        return w, h

    @property
    def frame(self) -> np.ndarray:
        return self.frames[self.current]

    def touch(self):
        self.version += 1

    def set_frame(self, i: int):
        self.current = i % len(self.frames)
        self.touch()

    def longer(self):
        """Add a frame (copy of the current one) after the current frame."""
        self.frames.insert(self.current + 1, self.frame.copy())
        self.current += 1
        self.touch()

    def shorter(self):
        if len(self.frames) > 1:
            del self.frames[self.current]
            self.current = min(self.current, len(self.frames) - 1)
            self.touch()

    def copy_frame(self):
        self.clipboard = self.frame.copy()

    def paste_frame(self):
        if self.clipboard is not None:
            w, h = self.size
            self.frames[self.current] = cv2.resize(self.clipboard, (w, h), interpolation=cv2.INTER_NEAREST)
            self.touch()

    def reset_frame(self):
        self.frames[self.current][:] = self.alpha_color
        self.touch()

    # ---------------------------------------------------------------- import
    def set_frames(self, frames: list[np.ndarray]):
        if not frames:
            return
        frames = frames[:MAX_FRAMES]
        h, w = frames[0].shape[:2]
        s = min(1.0, MAX_SIZE / max(w, h))
        size = (max(1, int(w * s)), max(1, int(h * s)))
        self.frames = [cv2.resize(f, size, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_NEAREST)
                       for f in frames]
        self.current = 0
        self.touch()

    def import_image(self, path: str) -> bool:
        """Replace the current frame with an image file (resized to the figure size)."""
        img = cv2.imread(path, cv2.IMREAD_COLOR)
        if img is None:
            return False
        self.snatch(img)
        return True

    def snatch(self, bgr: np.ndarray):
        """Put a BGR image (e.g. a video frame) into the current frame."""
        w, h = self.size
        self.frames[self.current] = cv2.cvtColor(cv2.resize(bgr, (w, h), interpolation=cv2.INTER_AREA),
                                                 cv2.COLOR_BGR2RGB)
        self.touch()

    def load_gif(self, path: str) -> bool:
        cap = cv2.VideoCapture(path)
        frames = []
        while True:
            ok, f = cap.read()
            if not ok:
                break
            frames.append(cv2.cvtColor(f, cv2.COLOR_BGR2RGB))
        cap.release()
        if not frames:
            img = cv2.imread(path, cv2.IMREAD_COLOR)
            if img is None:
                return False
            frames = [cv2.cvtColor(img, cv2.COLOR_BGR2RGB)]
        self.set_frames(frames)
        return True

    # ---------------------------------------------------------------- save
    def to_dict(self) -> dict:
        enc = [base64.b64encode(cv2.imencode(".png", cv2.cvtColor(f, cv2.COLOR_RGB2BGR))[1]).decode()
               for f in self.frames]
        return {"frames": enc, "alpha": list(self.alpha_color), "current": self.current}

    def from_dict(self, d: dict):
        """Load from saved data. Defensive: files may be hand-edited or come from elsewhere."""
        frames = []
        for s in list(d.get("frames", []))[:MAX_FRAMES]:
            try:
                buf = np.frombuffer(base64.b64decode(s, validate=True), np.uint8)
                img = cv2.imdecode(buf, cv2.IMREAD_COLOR) if buf.size else None
            except (ValueError, TypeError, cv2.error):
                continue
            if img is None or img.size == 0:
                continue
            frames.append(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
        if frames:
            self.set_frames(frames)  # one common size, capped at MAX_SIZE
        alpha = d.get("alpha", (0, 0, 0))
        try:
            if len(alpha) == 3:
                self.alpha_color = tuple(min(max(int(c), 0), 255) for c in alpha)
        except (TypeError, ValueError):
            pass
        try:
            cur = int(d.get("current", 0))
        except (TypeError, ValueError):
            cur = 0
        self.current = min(max(cur, 0), len(self.frames) - 1)
        self.touch()

    def save(self, path: str):
        with open(path, "w") as f:
            json.dump(self.to_dict(), f)

    def load(self, path: str):
        with open(path) as f:
            self.from_dict(json.load(f))

    # ---------------------------------------------------------------- render data
    def atlas(self) -> tuple[np.ndarray, int]:
        """All frames side by side as one RGBA strip (alpha 0 = alpha color). Returns (atlas, n)."""
        strip = np.concatenate(self.frames, axis=1)
        a = np.where(np.all(strip == np.array(self.alpha_color, np.uint8), axis=2), 0, 255).astype(np.uint8)
        return np.ascontiguousarray(np.dstack([strip, a])), len(self.frames)
