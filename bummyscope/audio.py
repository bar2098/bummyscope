"""Audio input analysis for audio-reactive modulation (optional: needs sounddevice).

Left channel drives the X oscillators, right channel drives the Y oscillators.
"""
from __future__ import annotations

import threading

import numpy as np

try:
    import sounddevice as sd
except Exception:  # PortAudio missing (e.g. bare Linux box) -> audio just disabled
    sd = None


class AudioInput:
    def __init__(self):
        self.level = np.zeros(2)        # RMS per channel, 0..~1
        self.centroid = np.zeros(2)     # spectral centroid per channel, 0..1
        self.scope = np.zeros((256, 2), np.float32)
        self.spectrum = np.zeros((128, 2), np.float32)
        self.error = ""
        self._stream = None
        self._lock = threading.Lock()

    @staticmethod
    def available() -> bool:
        return sd is not None

    @staticmethod
    def devices() -> list[tuple[int, str]]:
        if sd is None:
            return []
        return [(i, d["name"]) for i, d in enumerate(sd.query_devices()) if d["max_input_channels"] > 0]

    def start(self, device=None):
        self.stop()
        if sd is None:
            self.error = "sounddevice/PortAudio not installed"
            return False
        try:
            info = sd.query_devices(device, "input")
            ch = min(2, int(info["max_input_channels"]))
            self._stream = sd.InputStream(device=device, channels=ch, blocksize=1024,
                                          samplerate=info["default_samplerate"], callback=self._cb)
            self._stream.start()
            self.error = ""
            return True
        except Exception as e:  # device busy, permission denied, etc.
            self.error = str(e)
            self._stream = None
            return False

    def stop(self):
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        self.level[:] = 0

    @property
    def running(self) -> bool:
        return self._stream is not None

    def _cb(self, indata, frames, t, status):
        x = indata if indata.shape[1] == 2 else np.repeat(indata, 2, axis=1)
        analyze = analyze_block(x)
        with self._lock:
            self.level, self.centroid, self.spectrum = analyze
            self.scope = x[:: max(1, len(x) // 256)][:256].astype(np.float32)


def analyze_block(x: np.ndarray):
    """x: (n, 2) float samples -> (rms[2], centroid[2], spectrum[128, 2])."""
    rms = np.sqrt(np.mean(x ** 2, axis=0))
    win = np.hanning(len(x))[:, None]
    mag = np.abs(np.fft.rfft(x * win, axis=0))
    bins = np.arange(mag.shape[0])[:, None]
    centroid = (mag * bins).sum(0) / np.maximum(mag.sum(0), 1e-9) / mag.shape[0]
    # log-ish downsample to 128 bands for display
    edges = np.unique(np.geomspace(1, mag.shape[0], 129).astype(int))
    spec = np.stack([mag[a:b].mean(0) for a, b in zip(edges[:-1], edges[1:])])
    spec = np.pad(spec, ((0, 128 - len(spec)), (0, 0)))
    return rms, np.clip(centroid * 4, 0, 1), np.log1p(spec).astype(np.float32)


class AudioArms:
    """'Arm to Audio': any param can follow the left or right input channel.

    For each armed param:  norm = Base + Change * (feature * Gain * 4)
    where feature is the RMS level (Amplitude mode) or spectral centroid
    (Frequency mode) of that channel, and Change is bipolar (direction).
    """

    def __init__(self):
        self.arms: dict[str, str] = {}      # param id -> "l" | "r"
        self.smooth = np.zeros(2)

    def signal(self, values: dict, audio: AudioInput) -> np.ndarray:
        out = np.zeros(2)
        for i, side in enumerate("lr"):
            a = f"audio.{side}_"
            feat = audio.level[i] if values[a + "mode"] == 0 else audio.centroid[i]
            self.smooth[i] += (feat - self.smooth[i]) * 0.5
            out[i] = self.smooth[i] * values[a + "gain"] * 4.0
        return out

    def apply(self, state, audio: AudioInput):
        if not self.arms:
            return
        from .params import REGISTRY
        v = state.values
        sig = self.signal(v, audio)
        for pid, side in list(self.arms.items()):
            if pid not in REGISTRY:
                continue
            i = 0 if side == "l" else 1
            a = f"audio.{side}_"
            state.set_norm(pid, v[a + "base"] + v[a + "change"] * sig[i])
