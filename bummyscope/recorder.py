"""Record the output to a video file on a background thread."""
from __future__ import annotations

import queue
import threading

import cv2
import numpy as np


class Recorder:
    def __init__(self, path: str, size: tuple[int, int], fps: float = 30.0):
        self.path = path
        self.writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
        self.ok = self.writer.isOpened()
        self.frames = 0
        self._q: queue.Queue = queue.Queue(maxsize=60)
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()

    def push(self, rgb: np.ndarray):
        try:
            self._q.put_nowait(rgb)
        except queue.Full:
            pass  # drop frames rather than stall the renderer

    def _run(self):
        while True:
            f = self._q.get()
            if f is None:
                break
            self.writer.write(cv2.cvtColor(f, cv2.COLOR_RGB2BGR))
            self.frames += 1

    def stop(self):
        self._q.put(None)
        self._t.join(timeout=5)
        self.writer.release()
