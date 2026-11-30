"""Oscillator math — CPU reference implementation.

The real-time oscillators run in the GLSL shader (synth.frag), but this module
mirrors them in NumPy so they can be unit-tested and so you can plot them
while learning.  `tests/test_oscillators.py` checks that both agree.

How a raster video oscillator works
-----------------------------------
A CRT draws the picture left→right, top→bottom.  If an audio-rate
oscillator is wired to brightness, its *phase* is effectively a function of
the beam position.  An oscillator "locked" to the horizontal scan
(X oscillator) repeats `freq` times per line → vertical bars.  One locked to
the vertical scan (Y oscillator) gives horizontal bars.  Adding a small
*sync offset* makes the pattern drift over time, because the oscillator is no
longer an exact multiple of the line/frame rate.  Here x, y are in [0, 1)
and the phase is:  p = x * freq + phase + t * sync
"""
from __future__ import annotations

import numpy as np

LUT_SIZE = 4096


def _hash(n: np.ndarray) -> np.ndarray:
    # Same integer-free hash the shader uses: fract(sin(n)*43758.5453)
    return np.mod(np.sin(n * 12.9898) * 43758.5453, 1.0)


def value_noise(p: np.ndarray) -> np.ndarray:
    i = np.floor(p)
    f = p - i
    f = f * f * (3 - 2 * f)
    return (_hash(i) * (1 - f) + _hash(i + 1) * f) * 2 - 1


def wave(kind: int, p: np.ndarray, lut: np.ndarray | None = None) -> np.ndarray:
    """Evaluate wave `kind` (index into params.WAVES) at phase p (cycles). Output in [-1, 1]."""
    p = np.asarray(p, dtype=np.float64)
    fr = np.mod(p, 1.0)
    if kind == 0:
        return np.sin(2 * np.pi * p)
    if kind == 1:
        return np.where(fr < 0.5, 1.0, -1.0)
    if kind == 2:
        return 2 * fr - 1
    if kind == 3:
        return 1 - 2 * fr
    if kind == 4:
        return 1 - 4 * np.abs(fr - 0.5)
    if kind == 5:
        return value_noise(p * 4.0)
    if kind in (6, 7):
        lut = attractor_lut() if lut is None else lut
        idx = (fr * LUT_SIZE).astype(int) % LUT_SIZE
        return lut[idx, kind - 6]
    raise ValueError(kind)


def apply_range(v: np.ndarray, mode: int) -> np.ndarray:
    if mode == 0:
        return v
    if mode == 1:
        return v * 0.5 + 0.5
    return -(v * 0.5 + 0.5)


def _normalize(a: np.ndarray) -> np.ndarray:
    a = a - a.min()
    return a / max(a.max(), 1e-9) * 2 - 1


def lorenz(n: int, dt=0.0012, sigma=10.0, rho=28.0, beta=8 / 3, skip=2000) -> np.ndarray:
    """Integrate the Lorenz system (RK4). Returns (n, 3) trajectory."""
    def f(s):
        x, y, z = s
        return np.array([sigma * (y - x), x * (rho - z) - y, x * y - beta * z])
    return _rk4(f, np.array([1.0, 1.0, 1.0]), n, dt, skip)


def rossler(n: int, dt=0.008, a=0.2, b=0.2, c=5.7, skip=2000) -> np.ndarray:
    def f(s):
        x, y, z = s
        return np.array([-y - z, x + a * y, b + z * (x - c)])
    return _rk4(f, np.array([1.0, 1.0, 1.0]), n, dt, skip)


def _rk4(f, s, n, dt, skip):
    out = np.empty((n, 3))
    for i in range(n + skip):
        k1 = f(s)
        k2 = f(s + dt / 2 * k1)
        k3 = f(s + dt / 2 * k2)
        k4 = f(s + dt * k3)
        s = s + dt / 6 * (k1 + 2 * k2 + 2 * k3 + k4)
        if i >= skip:
            out[i - skip] = s
    return out


_LUT_CACHE: np.ndarray | None = None


def attractor_lut() -> np.ndarray:
    """(LUT_SIZE, 2) float32 table: column 0 = Lorenz x, column 1 = Rössler x, both in [-1, 1].

    The shader samples this as a 1-D texture so a chaotic attractor can be used
    exactly like any other periodic waveform.
    """
    global _LUT_CACHE
    if _LUT_CACHE is None:
        # ~5 attractor loops per wave cycle: chaotic but still reads as a wave.
        lz = _normalize(lorenz(LUT_SIZE)[:, 0])
        rs = _normalize(rossler(LUT_SIZE)[:, 0])
        _LUT_CACHE = np.stack([lz, rs], axis=1).astype(np.float32)
    return _LUT_CACHE


def hsv_to_rgb(h, s, v):
    """Vectorised HSV→RGB, identical to the shader's hsv2rgb."""
    h = np.mod(h, 1.0)
    k = np.stack([np.mod(5 + h * 6, 6), np.mod(3 + h * 6, 6), np.mod(1 + h * 6, 6)], -1)
    rgb = v[..., None] - v[..., None] * s[..., None] * np.clip(np.minimum(k, 4 - k), 0, 1)
    return rgb


def render_synth(values: dict, w=64, h=48, xframe=(0.0, 0.0, 0.0), yframe=(0.0, 0.0, 0.0)) -> np.ndarray:
    """Pure-NumPy render of the oscillator bank (beam model, no FM). Returns (h, w, 3) RGB in [0,1].

    Mirrors shaders/synth.frag exactly; `xframe`/`yframe` are the per-oscillator
    frame phase accumulators the renderer keeps.  Used by tests as ground truth
    and for patch-slot thumbnails.
    """
    lut = attractor_lut()
    x = (np.arange(w) + 0.5) / w
    row = np.arange(h, dtype=np.float64)
    X, ROW = np.meshgrid(x, row)
    acc = np.zeros((h, w, 3))
    for i in (1, 2, 3):
        g = lambda k: values[f"osc{i}.{k}"]
        xf, yf = g("xfreq"), g("yfreq")
        px = xf * X + np.mod((xf + g("xsync")) * ROW, 1.0) + xframe[i - 1] + g("xphase")
        py = yf * (ROW + X) / h + yframe[i - 1] + g("yphase")
        wx = wave(g("xwave"), px, lut) * g("xvol")
        wy = wave(g("ywave"), py, lut) * g("yvol")
        c = g("combine")
        if c == 0:
            o = wx + wy
        elif c == 1:
            o = wx * wy
        elif c == 2:
            o = np.maximum(wx, wy)
        else:
            o = np.abs(wx - wy)
        o = apply_range(o, g("range"))
        acc += o[..., None] * np.array([g("h"), g("s"), g("v")])
    base = np.array([values["synth.bh"], values["synth.bs"], values["synth.bv"]])
    col = base + acc
    if values["synth.color"] == 0:
        rgb = hsv_to_rgb(col[..., 0], np.clip(col[..., 1], 0, 1), np.clip(col[..., 2], 0, 1))
    else:
        rgb = np.clip(col, 0, 1)
    return rgb * values["synth.master"]
