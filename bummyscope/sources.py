"""Video sources: capture cards / webcams and video files, decoded on threads.

OpenCV picks the native capture API per OS:
  macOS  -> AVFoundation     Linux -> V4L2     Windows -> DirectShow
File decode uses FFmpeg and asks for hardware acceleration (VAAPI/VDPAU on
Linux, VideoToolbox on macOS) when the OpenCV build supports it, falling back
to software otherwise.
"""
from __future__ import annotations

import glob
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import cv2
import numpy as np

def redact_url(url: str) -> str:
    """Hide credentials (rtsp://user:pass@host -> rtsp://***@host) for display and saving.

    Uses the same rule as FFmpeg rather than urllib, so odd URLs can't slip a
    password past us: the authority runs from '://' to the first '/' or '?',
    and everything before its last '@' is userinfo.
    """
    if "://" not in url:
        return url
    scheme, rest = url.split("://", 1)
    cut = len(rest)
    for ch in "/?":
        i = rest.find(ch)
        if i != -1:
            cut = min(cut, i)
    authority, tail = rest[:cut], rest[cut:]
    if "@" not in authority:
        return url
    return f"{scheme}://***@{authority.rsplit('@', 1)[1]}{tail}"


IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}


def capture_backend() -> int:
    if sys.platform == "darwin":
        return cv2.CAP_AVFOUNDATION
    if sys.platform.startswith("linux"):
        return cv2.CAP_V4L2
    if sys.platform == "win32":
        return cv2.CAP_DSHOW
    return cv2.CAP_ANY


def list_capture_devices() -> list[tuple[int, str]]:
    """Best-effort (index, name) list without opening devices."""
    if sys.platform.startswith("linux"):
        out = []
        for path in sorted(glob.glob("/sys/class/video4linux/video*"), key=lambda p: int(p.rsplit("video", 1)[1])):
            idx = int(path.rsplit("video", 1)[1])
            try:
                name = Path(path, "name").read_text().strip()
            except OSError:
                name = f"/dev/video{idx}"
            out.append((idx, name))
        return out
    if sys.platform == "darwin":
        try:
            data = json.loads(subprocess.run(["system_profiler", "SPCameraDataType", "-json"],
                                             capture_output=True, text=True, timeout=5).stdout)
            cams = data.get("SPCameraDataType", [])
            return [(i, c.get("_name", f"Camera {i}")) for i, c in enumerate(cams)]
        except Exception:
            pass
    return [(i, f"Device {i}") for i in range(4)]


def open_file_capture(path: str) -> cv2.VideoCapture:
    params = []
    if hasattr(cv2, "CAP_PROP_HW_ACCELERATION"):
        params = [cv2.CAP_PROP_HW_ACCELERATION, cv2.VIDEO_ACCELERATION_ANY]
    cap = cv2.VideoCapture(path, cv2.CAP_ANY, params) if params else cv2.VideoCapture(path)
    if not cap.isOpened():
        cap = cv2.VideoCapture(path)
    return cap


def open_device_capture(index: int, width=1280, height=720) -> cv2.VideoCapture:
    cap = cv2.VideoCapture(index, capture_backend())
    if not cap.isOpened():
        cap = cv2.VideoCapture(index)
    if cap.isOpened():
        if sys.platform.startswith("linux"):
            # Most USB capture cards only reach 720p/1080p at full rate in MJPG.
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return cap


class VideoSource:
    """One input (file, image or device) decoding on a background thread.

    The render loop calls `latest()` and gets the newest frame + a counter, so
    a slow decoder never blocks rendering.
    """

    def __init__(self):
        self.kind = "off"          # off | file | image | capture
        self.name = ""
        self.error = ""
        self.paused = False
        self.loop = True
        self.loop_start = 0.0
        self.loop_end = 1.0
        self.speed = 1.0
        self.fps = 30.0
        self.frame_count = 0
        self.pos_frame = 0
        self._frame: np.ndarray | None = None
        self._frame_id = 0
        self._seek: float | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._cap: cv2.VideoCapture | None = None

    # ------------------------------------------------------------ control
    def open_file(self, path: str) -> bool:
        """Video file, image, or network stream URL (rtsp/http/udp/srt via FFmpeg)."""
        self.close()
        is_url = "://" in path
        self.name = redact_url(path) if is_url else os.path.basename(path)
        if not is_url and Path(path).suffix.lower() in IMAGE_EXTS:
            img = cv2.imread(path, cv2.IMREAD_COLOR)
            if img is None:
                self.error = f"cannot read {self.name}"
                return False
            self.kind = "image"
            self.frame_count = 1
            self._publish(img)
            return True
        cap = open_file_capture(path)
        if not cap.isOpened():
            self.error = f"cannot open {self.name}"  # name is already redacted
            return False
        self._cap = cap
        self.kind = "file"
        self.fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        if not (1 <= self.fps <= 240):
            self.fps = 30.0
        self.frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
        self._start(self._run_file)
        return True

    def open_capture(self, index: int) -> bool:
        self.close()
        cap = open_device_capture(index)
        if not cap.isOpened():
            self.error = f"cannot open capture device {index}"
            return False
        self._cap = cap
        self.kind = "capture"
        self.name = f"Capture {index}"
        self._start(self._run_capture)
        return True

    def close(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
        self._thread = None
        if self._cap is not None:
            self._cap.release()
        self._cap = None
        self.kind = "off"
        self.error = ""
        with self._lock:
            self._frame = None

    def seek(self, norm: float):
        self._seek = min(max(norm, 0.0), 1.0)

    @property
    def position(self) -> float:
        return self.pos_frame / self.frame_count if self.frame_count > 1 else 0.0

    def latest(self) -> tuple[np.ndarray | None, int]:
        with self._lock:
            return self._frame, self._frame_id

    # ------------------------------------------------------------ threads
    def _start(self, target):
        self._stop = threading.Event()
        self._thread = threading.Thread(target=target, daemon=True)
        self._thread.start()

    def _publish(self, frame):
        with self._lock:
            self._frame = frame
            self._frame_id += 1

    def _run_capture(self):
        cap, stop = self._cap, self._stop
        fails = 0
        while not stop.is_set():
            ok, frame = cap.read()
            if not ok:
                fails += 1
                if fails > 100:
                    self.error = "capture lost"
                    return
                time.sleep(0.01)
                continue
            fails = 0
            if not self.paused:
                self._publish(frame)

    def _run_file(self):
        cap, stop = self._cap, self._stop
        next_t = time.perf_counter()
        while not stop.is_set():
            n = max(self.frame_count, 1)
            if self._seek is not None:
                cap.set(cv2.CAP_PROP_POS_FRAMES, int(self._seek * (n - 1)))
                self.pos_frame = int(self._seek * (n - 1))
                self._seek = None
                if self.paused:  # show the seeked frame even when paused
                    ok, frame = cap.read()
                    if ok:
                        self._publish(frame)
                        cap.set(cv2.CAP_PROP_POS_FRAMES, self.pos_frame)
            if self.paused:
                time.sleep(0.02)
                next_t = time.perf_counter()
                continue
            start_f = int(min(self.loop_start, self.loop_end) * (n - 1))
            end_f = int(max(self.loop_start, self.loop_end) * (n - 1))
            if self.pos_frame >= end_f and n > 1:
                if self.loop:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, start_f)
                    self.pos_frame = start_f
                else:
                    self.paused = True
                    continue
            ok, frame = cap.read()
            if not ok:
                if self.loop:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, start_f)
                    self.pos_frame = start_f
                    continue
                self.paused = True
                continue
            self.pos_frame += 1
            self._publish(frame)
            next_t += 1.0 / (self.fps * max(self.speed, 0.05))
            delay = next_t - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            else:
                next_t = time.perf_counter()
