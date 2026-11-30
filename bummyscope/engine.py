"""Engine: owns params, sources, audio and the renderer; advances one frame per tick.

Qt-free so it runs in tests with a standalone GL context.
"""
from __future__ import annotations

import time

import moderngl

from .audio import AudioArms, AudioInput
from .params import NUM_LAYERS, ParamState
from .patches import Morph, PatchBank
from .renderer import Renderer
from .sources import VideoSource


class Engine:
    def __init__(self, ctx: moderngl.Context, state: ParamState | None = None):
        self.state = state or ParamState()
        self.renderer = Renderer(ctx, self.state)
        self.sources = [VideoSource() for _ in range(NUM_LAYERS)]
        self._seen = [-1] * NUM_LAYERS
        self._ticks = [0] * NUM_LAYERS
        self.audio = AudioInput()
        self.audio_arms = AudioArms()
        self.t0 = time.perf_counter()
        self.fps = 0.0
        self._last = time.perf_counter()
        self.state.listen(self._on_param)
        self.recorder = None
        self.bank = PatchBank()
        self.morph = Morph()

    # keep source threads in sync with playback params
    def _on_param(self, pid: str, value):
        if not pid.startswith("layer"):
            return
        n = int(pid[5]) - 1
        key = pid.split(".", 1)[1]
        src = self.sources[n]
        if key == "play":
            src.paused = value == 1
        elif key == "loop":
            src.loop = value == 1
        elif key == "loop_start":
            src.loop_start = value
        elif key == "loop_end":
            src.loop_end = value
        elif key == "speed":
            src.speed = value
        elif key == "position":
            src.seek(value)
        elif key == "source" and value == 0:
            src.close()
            self.renderer.clear_layer(n)

    def open_file(self, n: int, path: str) -> bool:
        ok = self.sources[n].open_file(path)
        if ok:
            from .sources import redact_url
            self.state.strings[f"layer{n+1}.path"] = redact_url(path)  # never persist credentials
            self.state.set(f"layer{n+1}.source", 1)
            self.state.set(f"layer{n+1}.online", 1)
            self._sync_source(n)
        return ok

    def open_capture(self, n: int, index: int) -> bool:
        ok = self.sources[n].open_capture(index)
        if ok:
            self.state.set(f"layer{n+1}.device", index)
            self.state.set(f"layer{n+1}.source", 2)
            self.state.set(f"layer{n+1}.online", 1)
            self._sync_source(n)
        return ok

    def _sync_source(self, n):
        v = self.state.values
        l = f"layer{n+1}."
        s = self.sources[n]
        s.paused = v[l + "play"] == 1
        s.loop = v[l + "loop"] == 1
        s.loop_start, s.loop_end, s.speed = v[l + "loop_start"], v[l + "loop_end"], v[l + "speed"]
        self._seen[n] = -1

    def tick(self, t: float | None = None):
        now = time.perf_counter()
        dt = now - self._last
        self._last = now
        if dt > 0:
            self.fps += (1.0 / dt - self.fps) * 0.05
        t = now - self.t0 if t is None else t
        self.morph.step(self.state, min(dt, 0.1))
        v = self.state.values
        for n, src in enumerate(self.sources):
            if src.kind == "off" or v[f"layer{n+1}.source"] == 0:
                self.renderer.layer_on[n] = False
                continue
            frame, fid = src.latest()
            if frame is None or fid == self._seen[n]:
                continue
            # Frame skip: only take every (skip+1)-th new frame -> stuttery strobe.
            self._ticks[n] += 1
            if self._ticks[n] % (int(v[f"layer{n+1}.frame_skip"]) + 1):
                continue
            self._seen[n] = fid
            self.renderer.upload_frame(n, frame)
        self.audio_arms.apply(self.state, self.audio)
        tex = self.renderer.render(t)
        if self.recorder is not None:
            self.recorder.push(self.renderer.read_output())
        return tex

    def shutdown(self):
        for s in self.sources:
            s.close()
        self.audio.stop()
        if self.recorder is not None:
            self.recorder.stop()
