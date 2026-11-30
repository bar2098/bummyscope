"""Parameter registry: the single source of truth for every knob, slider and switch.

Every controllable value in the synth is a `Param` with a stable string id
(e.g. "osc1.xfreq").  The UI binds widgets to ids, MIDI maps CCs to ids,
patches are just {id: value} dicts, and the renderer reads values by id.
Keeping all of that in one table is what makes MIDI-learn and patch
save/load "free" for every new feature.
"""
from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass, field
from typing import Callable, Iterable

WAVES = ["SINE", "SQUARE", "RAMP u", "RAMP d", "TRIANGLE", "NOISE", "LORENZ", "RÖSSLER"]
RANGES = ["-1 <> 1", "0 <> 1", "0 <> -1"]
BLEND_MODES = ["Replace", "Add", "Add Inv", "Add Diff", "Multiply", "Sub Inv", "Sub Diff",
               "Screen", "Lighten", "Darken", "Overlay"]
NUM_OSC = 3
NUM_LAYERS = 5
RESOLUTIONS = ["320x240", "480x360", "640x480", "960x720", "1280x720", "1920x1080"]


@dataclass
class Param:
    id: str
    label: str
    kind: str = "float"          # float | int | choice
    default: float = 0.0
    min: float = 0.0
    max: float = 1.0
    choices: list[str] = field(default_factory=list)
    curve: str = "lin"           # lin | exp (exp = finer control near min)
    randomizable: bool = True

    def __post_init__(self):
        if self.kind == "choice":
            self.min, self.max = 0, len(self.choices) - 1

    def clamp(self, v: float):
        if self.kind in ("int", "choice"):
            return int(min(max(round(v), self.min), self.max))
        if not math.isfinite(v):
            return self.default
        return float(min(max(v, self.min), self.max))

    def to_norm(self, v: float) -> float:
        span = self.max - self.min
        if span == 0:
            return 0.0
        n = (self.clamp(v) - self.min) / span
        return math.sqrt(n) if self.curve == "exp" else n

    def from_norm(self, n: float):
        n = min(max(n, 0.0), 1.0)
        if self.curve == "exp":
            n = n * n
        return self.clamp(self.min + n * (self.max - self.min))


REGISTRY: dict[str, Param] = {}


def _p(id, label, kind="float", default=0.0, mn=0.0, mx=1.0, choices=None, curve="lin", rnd=True):
    REGISTRY[id] = Param(id, label, kind, default, mn, mx, choices or [], curve, rnd)


def _hsv(prefix, labels=("H", "S", "V"), default=(0.0, 0.0, 0.0), mn=0.0, mx=1.0):
    for suf, lab, d in zip(("h", "s", "v"), labels, default):
        _p(f"{prefix}{suf}", lab, default=d, mn=mn, mx=mx)


# ---------------------------------------------------------------- synthesizer
_p("synth.master", "Master", default=1.0)
# Fade + Rate: crossfade when switching patch slots (Rate = speed; 1 = instant-ish)
_p("synth.fade", "Fade", "choice", 1, choices=["Off", "On"], rnd=False)
_p("synth.rate", "Rate", default=0.7, rnd=False)
_p("synth.color", "Color", "choice", 0, choices=["HSV", "RGB"])
_p("synth.bh", "BH", default=0.0)
_p("synth.bs", "BS", default=0.0)
_p("synth.bv", "BV", default=0.0)

# Beam model (see shaders/synth.frag):
#   X Freq = cycles per scanline, Y Freq = cycles per frame (up to ~20),
#   X/Y Sync = phase offset added at every line / frame start.
# Init patch is black: raise an oscillator's V and the screen flashes (Y Freq 0.1
# cycles/frame); then X/Y Freq and Sync pull bars and patterns out of it.
for i in range(1, NUM_OSC + 1):
    o = f"osc{i}."
    _p(o + "xfreq", "X Freq", default=0.0, mx=20.0, curve="exp")
    _p(o + "yfreq", "Y Freq", default=0.1, mx=20.0, curve="exp")
    _p(o + "range", "Range", "choice", 0, choices=RANGES)
    _p(o + "xvol", "X Vol", default=0.7)
    _p(o + "xphase", "X Phase", default=0.0)
    _p(o + "yvol", "Y Vol", default=0.7)
    _p(o + "yphase", "Y Phase", default=0.0)
    _p(o + "xwave", "X Wave", "choice", 0, choices=WAVES)
    _p(o + "ywave", "Y Wave", "choice", 0, choices=WAVES)
    _p(o + "xsync", "X Sync", default=0.0)   # phase offset (cycles) added at each line start
    _p(o + "ysync", "Y Sync", default=0.0)   # phase offset (cycles) added at each frame start
    _p(o + "combine", "Combine", "choice", 0, choices=["Add", "Multiply", "Max", "Diff"])
    _p(o + "fm", "FM", default=0.0)  # phase-mod from the previous oscillator
    _p(o + "h", "H", default=0.0)
    _p(o + "s", "S", default=0.0)
    _p(o + "v", "V", default=0.0)

# ---------------------------------------------------------------- source layers
for n in range(1, NUM_LAYERS + 1):
    l = f"layer{n}."
    _p(l + "source", "Source", "choice", 0, choices=["Off", "File", "Capture"], rnd=False)  # what is loaded
    _p(l + "online", "Layer", "choice", 1, choices=["Offline", "Online"], rnd=False)  # on/off, keeps input loaded
    _p(l + "device", "Device", "int", 0, 0, 15, rnd=False)
    # keying ("Alpha")
    _p(l + "key_mode", "Key", "choice", 0, choices=["Off", "Luma", "Chroma", "HSV"])
    _p(l + "key_h", "H", default=0.33)
    _p(l + "key_s", "S", default=0.8)
    _p(l + "key_v", "V", default=0.8)
    _p(l + "key_thresh", "Alpha Threshold", default=0.25)
    _p(l + "key_soft", "Softness", default=0.1)
    _p(l + "key_spill", "Spill", default=0.0)
    _p(l + "key_invert", "Invert", "choice", 0, choices=["Normal", "Invert"])
    # geometry
    _p(l + "x", "X", default=0.0, mn=-1.0, mx=1.0)
    _p(l + "y", "Y", default=0.0, mn=-1.0, mx=1.0)
    _p(l + "scale", "Scale", default=1.0, mn=0.1, mx=4.0, curve="exp")
    _p(l + "rotate", "Rotate", default=0.0, mn=-1.0, mx=1.0)
    _p(l + "hbend", "Horizontal Bend", default=0.0, mn=-1.0, mx=1.0)
    _p(l + "vbend", "Vertical Bend", default=0.0, mn=-1.0, mx=1.0)
    _p(l + "bend", "Bend", "choice", 0, choices=["Bend Off", "Bend On"])
    _p(l + "shape", "Shape", "choice", 0, choices=["Square", "Lens", "Sphere", "Twist"])
    _p(l + "weight", "Weight", "choice", 0, choices=["Light", "Heavy"])
    # presentation
    _p(l + "xmirror", "X Mirror", default=0.0)
    _p(l + "xmirror_side", "X Side", "choice", 0, choices=["Left", "Right"])
    _p(l + "ymirror", "Y Mirror", default=0.0)
    _p(l + "ymirror_side", "Y Side", "choice", 0, choices=["Top", "Bottom"])
    _p(l + "blend", "Blend Mode", "choice", 0, choices=BLEND_MODES)
    _p(l + "volume", "Volume", default=1.0)
    _p(l + "hue", "Hue", default=0.0, mn=-0.5, mx=0.5)
    _p(l + "sat", "Sat", default=1.0, mx=2.0)
    _p(l + "bright", "Bright", default=1.0, mx=2.0)
    _p(l + "contrast", "Contrast", default=1.0, mx=2.0)
    # updating / playback
    _p(l + "play", "Play", "choice", 0, choices=["Play", "Pause"], rnd=False)
    _p(l + "clear", "Clear", "choice", 0, choices=["Clear", "Flood"])
    _p(l + "frame_skip", "Frame Skip", "int", 0, 0, 30)
    _p(l + "loop", "Loop", "choice", 1, choices=["Loop Off", "Loop On"], rnd=False)
    _p(l + "loop_start", "Loop Start", default=0.0, rnd=False)
    _p(l + "loop_end", "Loop End", default=1.0, rnd=False)
    _p(l + "position", "Position", default=0.0, rnd=False)
    _p(l + "speed", "Speed", default=1.0, mn=0.1, mx=4.0, curve="exp", rnd=False)

# ---------------------------------------------------------------- layer helpers
NUM_PARTS = 5
SHAPES = ["Circles", "Polygons", "Spinlines", "Spincircles", "Y Grid", "X Grid", "Tunnel", "Function"]


def _geometry_presentation(l: str, scale=True):
    """Geometry + Presentation + Clear/Flood shared by Arabesque and Figure parts."""
    _p(l + "x", "X", default=0.0, mn=-1.0, mx=1.0)
    _p(l + "y", "Y", default=0.0, mn=-1.0, mx=1.0)
    if scale:
        _p(l + "scale", "Scale", default=1.0, mn=0.1, mx=4.0, curve="exp")
    _p(l + "hbend", "Horizontal Bend", default=0.0, mn=-1.0, mx=1.0)
    _p(l + "vbend", "Vertical Bend", default=0.0, mn=-1.0, mx=1.0)
    _p(l + "bend", "Bend", "choice", 0, choices=["Bend Off", "Bend On"])
    _p(l + "shape", "Shape", "choice", 0, choices=["Square", "Lens", "Sphere", "Twist"])
    _p(l + "weight", "Weight", "choice", 0, choices=["Light", "Heavy"])
    _p(l + "xmirror", "X Mirror", default=0.0)
    _p(l + "xmirror_side", "X Side", "choice", 0, choices=["Left", "Right"])
    _p(l + "ymirror", "Y Mirror", default=0.0)
    _p(l + "ymirror_side", "Y Side", "choice", 0, choices=["Top", "Bottom"])
    _p(l + "blend", "Blend Mode", "choice", 1, choices=BLEND_MODES)
    _p(l + "volume", "Volume", default=1.0)
    _p(l + "clear", "Clear", "choice", 0, choices=["Clear", "Flood"])


# ---------------------------------------------------------------- arabesque (recursive shapes)
for n in range(1, NUM_PARTS + 1):
    a = f"ar{n}."
    _p(a + "online", "System", "choice", 0, choices=["Offline", "Online"], rnd=False)
    _p(a + "form", "Shape", "choice", (n - 1) % len(SHAPES), choices=SHAPES)
    _p(a + "order", "Order", "int", 5, 1, 16)
    _p(a + "depth", "Depth", "int", 16, 1, 64)
    _p(a + "increment", "Increment", default=0.06, mx=0.5, curve="exp")
    _p(a + "rot_mode", "Rotation", "choice", 1, choices=["Still", "Rotate"])
    _p(a + "rot_speed", "Rotation Speed", default=0.1, mn=-1.0, mx=1.0)
    _p(a + "rot_inc", "Rotation Inc", default=0.02, mn=-0.5, mx=0.5)
    _p(a + "rad_amount", "Radius Amount", default=0.2)
    _p(a + "rad_speed", "Radius Speed", default=0.2, mn=-1.0, mx=1.0)
    _p(a + "rad_inc", "Radius Inc", default=0.05, mn=-0.5, mx=0.5)
    _p(a + "fx_mode", "X", "choice", 0, choices=["linear", "sqrt"])
    _p(a + "fcomb", "Function", "choice", 0, choices=["f(x)", "f(y)", "f(x,y)", "f(y,x)"])
    _p(a + "fy_mode", "Y", "choice", 0, choices=["linear", "sqrt"])
    _p(a + "color_mode", "Color", "choice", 0, choices=["Cycle", "Deep"])
    _p(a + "line_mode", "Line", "choice", 0, choices=["Line", "Fill"])
    _p(a + "draw_mode", "Draw", "choice", 0, choices=["Normal", "Additive"])
    _p(a + "zoom", "Zoom", default=1.0, mn=0.1, mx=4.0, curve="exp")
    _p(a + "width", "Line Width", default=0.3)
    for c, (freq, phase) in zip("abc", [(1.0, 0.0), (1.3, 0.33), (0.7, 0.66)]):
        _p(a + f"{c}_vol", f"{c.upper()} Vol", default=0.5)
        _p(a + f"{c}_freq", f"{c.upper()} Freq", default=freq, mx=8.0, curve="exp")
        _p(a + f"{c}_base", f"{c.upper()} Base", default=0.5)
        _p(a + f"{c}_phase", f"{c.upper()} Phase", default=phase)
        _p(a + f"{c}_wave", f"{c.upper()} Wave", "choice", 0, choices=WAVES)
    _geometry_presentation(a, scale=False)

# ---------------------------------------------------------------- figure (sprite engine)
LFO_KEYS = ("amount", "freq", "phase", "wave", "rand")
for n in range(1, NUM_PARTS + 1):
    f = f"fig{n}."
    _p(f + "online", "Figure", "choice", 0, choices=["Offline", "Online"], rnd=False)
    _p(f + "mode", "Mode", "choice", 0, choices=["Sprite", "Pattern", "Fractal"])
    _p(f + "anim_mode", "Playback", "choice", 0, choices=["Forward", "Backward", "Back-Forth"])
    _p(f + "anim_rate", "Rate", default=8.0, mx=60.0, curve="exp")
    _p(f + "size", "Size", default=0.3, mn=0.02, mx=2.0, curve="exp")
    _p(f + "threshold", "Alpha Threshold", default=0.05)
    for lfo, label in (("xlfo", "X"), ("ylfo", "Y"), ("slfo", "Scale")):
        _p(f + f"{lfo}_amount", f"{label} Vol", default=0.0)
        _p(f + f"{lfo}_freq", f"{label} Freq", default=0.3, mx=10.0, curve="exp")
        _p(f + f"{lfo}_phase", f"{label} Phase", default=0.25 if lfo == "ylfo" else 0.0)
        _p(f + f"{lfo}_wave", f"{label} Wave", "choice", 0, choices=WAVES)
        _p(f + f"{lfo}_rand", "Randomness", default=0.0)
    _geometry_presentation(f)

# ---------------------------------------------------------------- extra: starfield
_p("sf.mode", "Mode", "choice", 0, choices=["Off", "X", "Y", "Z", "X+Y", "X-Y"])
_hsv("sf.", default=(0.6, 0.2, 1.0))
_p("sf.blend", "Blend Mode", "choice", 1, choices=BLEND_MODES)
_p("sf.vol", "Vol", default=1.0)
_p("sf.sort", "Sorting", "choice", 0, choices=["Off", "On"])
_p("sf.pos", "Pos", "int", 4, 0, 4)   # pipeline position: drawn after stage 0..4
_p("sf.speed", "Speed", default=0.3, mn=-1.0, mx=1.0)
_p("sf.amount", "Amount", default=0.5)
_p("sf.depth", "Depth", default=0.5)

# ---------------------------------------------------------------- extra: scanlines
_p("sl.mode", "Mode", "choice", 0, choices=["Off", "X", "Y", "X+Y", "X-Y"])
_hsv("sl.a", ("A-H", "A-S", "A-V"), default=(0.0, 0.0, 0.0))
_hsv("sl.b", ("B-H", "B-S", "B-V"), default=(0.8, 1.0, 0.0))
_p("sl.vol", "Vol", default=0.8)
_p("sl.pos", "Pos", "int", 4, 0, 4)
_p("sl.amount", "Amount", "int", 120, 1, 400)
_p("sl.size", "Size", "int", 50, 1, 100)
_p("sl.area", "Area", default=1.0)
_p("sl.freq", "Freq", default=2.0, mx=32.0, curve="exp")
_p("sl.center", "Center", default=0.5)
_p("sl.phase", "Phase", default=0.0)
_p("sl.bwave", "B Wave", "choice", 0, choices=WAVES)
_p("sl.blend", "Blend Mode", "choice", 4, choices=BLEND_MODES)
_p("sl.jitter", "Jitter", default=0.0)
_p("sl.bend", "Bend", default=0.0, mn=-1.0, mx=1.0)
_p("sl.scroll", "Scroll", default=0.0, mn=-1.0, mx=1.0)

# ---------------------------------------------------------------- extra: distortion
_p("dist.mode", "Mode", "choice", 0, choices=["Off", "A", "B", "C-R", "C-G", "C-B", "D"])
_p("dist.amount", "Amount", default=0.3)
_p("dist.radius", "Radius", default=0.5)
_p("dist.hbend", "Horizontal Bend", default=0.0, mn=-1.0, mx=1.0)
_p("dist.vbend", "Vertical Bend", default=0.0, mn=-1.0, mx=1.0)
_p("dist.speed", "Speed", default=0.3, mn=-1.0, mx=1.0)

# ---------------------------------------------------------------- extra: pixel mask
_p("pm.mode", "Mode", "choice", 0, choices=["Off", "A", "AB", "ABC", "ABCB", "Random"])
for c, rgb in zip("abc", [(1, 0, 0), (0, 1, 0), (0, 0, 1)]):
    for ch, val in zip("rgb", rgb):
        _p(f"pm.{c}{ch}", f"{c.upper()}-{ch.upper()}", default=float(val))
_p("pm.vol", "Vol", default=0.7)
_p("pm.offset", "Offset Rate", "int", 0, -20, 20)
_p("pm.degrade", "Degrade", default=0.0)
_p("pm.size", "Mask Size", "int", 3, 1, 12)

# ---------------------------------------------------------------- extra: GL / feedback / CRT
_p("gl.update_rate", "Pixel Update Rate", default=1.0)
_p("gl.feedback", "Feedback", default=0.0)
_p("gl.fb_mode", "FB Mode", "choice", 0, choices=["Max", "Mix", "Add", "Diff"])
_p("gl.fb_hue", "FB Hue", default=0.0, mn=-0.2, mx=0.2)
_p("gl.xdir", "X Direction", default=0.0, mn=-1.0, mx=1.0)
_p("gl.ydir", "Y Direction", default=0.0, mn=-1.0, mx=1.0)
_p("gl.zoom", "Zoom", default=0.0, mn=-1.0, mx=1.0)
_p("gl.rotation", "Rotation", default=0.0, mn=-1.0, mx=1.0)
_p("gl.pixel_size", "Pixel Size", default=1.0, mn=1.0, mx=32.0, curve="exp")
_p("gl.renderer", "Renderer", "choice", 0, choices=["Rough Pixels", "Smooth Pixels", "Texture"])
_p("gl.barrel", "Barrel Shader", default=0.0)
_p("gl.blur", "Blur Shader", default=0.0)
_p("gl.aa", "AA", "choice", 0, choices=["Off", "On"])
_p("gl.glow", "Glow", default=0.0)
_p("gl.vignette", "Vignette", default=0.0)

# ---------------------------------------------------------------- audio reactivity
for side in ("l", "r"):
    a = f"audio.{side}_"
    _p(a + "mode", "Mode", "choice", 0, choices=["Amplitude", "Frequency"], rnd=False)
    _p(a + "gain", "Gain", default=0.0, rnd=False)
    _p(a + "base", "Base", default=0.0, rnd=False)
    _p(a + "change", "Change", default=0.5, mn=-1.0, mx=1.0, rnd=False)

# ---------------------------------------------------------------- setup
_p("setup.res", "Resolution", "choice", 2, choices=RESOLUTIONS, rnd=False)


# ---------------------------------------------------------------- groups (for tab-scoped randomize/copy)
def ids_with_prefix(*prefixes: str) -> list[str]:
    return [k for k in REGISTRY if k.startswith(prefixes)]


GROUPS = {
    "synth": lambda: ids_with_prefix("synth.", "osc"),
    "layer": lambda n: ids_with_prefix(f"layer{n}."),
    "extra": lambda: ids_with_prefix("sf.", "sl.", "dist.", "pm.", "gl.", "audio."),
    "arabesque": lambda n: ids_with_prefix(f"ar{n}."),
    "figure": lambda n: ids_with_prefix(f"fig{n}."),
}


class ParamState:
    """Holds current values and notifies listeners on change.

    Listeners get (param_id, value).  This class has no Qt dependency so it is
    trivially testable; the Qt layer wraps it with a signal bridge.
    """

    def __init__(self):
        self.values: dict[str, float] = {k: p.default for k, p in REGISTRY.items()}
        self.strings: dict[str, str] = {}   # non-numeric settings (file paths, etc.)
        self._listeners: list[Callable[[str, float], None]] = []

    def listen(self, fn: Callable[[str, float], None]):
        self._listeners.append(fn)

    def __getitem__(self, pid: str):
        return self.values[pid]

    def set(self, pid: str, value, notify=True):
        p = REGISTRY.get(pid)
        if p is None:
            return
        v = p.clamp(value)
        if self.values.get(pid) == v:
            return
        self.values[pid] = v
        if notify:
            for fn in self._listeners:
                fn(pid, v)

    def set_norm(self, pid: str, n: float):
        p = REGISTRY.get(pid)
        if p is not None:
            self.set(pid, p.from_norm(n))

    def update(self, d: dict, notify=True):
        for k, v in d.items():
            if isinstance(v, (int, float)):
                self.set(k, v, notify)

    def reset(self, ids: Iterable[str] | None = None):
        for k in ids if ids is not None else REGISTRY:
            self.set(k, REGISTRY[k].default)

    def randomize(self, ids: Iterable[str], rng: random.Random | None = None, amount=1.0):
        rng = rng or random.Random()
        for k in ids:
            p = REGISTRY[k]
            if not p.randomizable:
                continue
            cur = p.to_norm(self.values[k])
            target = rng.random()
            self.set(k, p.from_norm(cur + (target - cur) * amount))

    def snapshot(self, ids: Iterable[str] | None = None) -> dict:
        ids = list(ids) if ids is not None else list(REGISTRY)
        return {k: self.values[k] for k in ids}

    def to_json(self) -> str:
        return json.dumps({"app": "bummyscope", "version": 1,
                           "params": self.snapshot(), "strings": self.strings}, indent=1)

    def load_json(self, text: str):
        data = json.loads(text)
        params = data.get("params", data)
        self.update({k: v for k, v in params.items() if k in REGISTRY})
        self.strings.update(data.get("strings", {}))


def remap_layer(d: dict, src: int, dst: int, kind: str = "layer") -> dict:
    """Rewrite layerN.* (or arN./figN.) keys so a copied part pastes onto another part."""
    a, b = f"{kind}{src}.", f"{kind}{dst}."
    return {(b + k[len(a):] if k.startswith(a) else k): v for k, v in d.items()}
