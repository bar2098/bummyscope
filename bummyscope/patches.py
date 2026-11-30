"""Synth patch slots (the five thumbnails on the Synthesizer tab) and morphing between them.

A slot holds every synth/oscillator parameter.  The selected slot is "live":
editing knobs edits it.  Switching slots stores the current settings into the
old slot, then (when Fade is on) glides continuous params to the new slot at
a speed set by Rate; switches such as waveforms change immediately.
"""
from __future__ import annotations

import json

from .params import GROUPS, REGISTRY, ParamState

NUM_SLOTS = 5


def patch_ids() -> list[str]:
    # Fade/Rate control the switching itself, so they are not part of a slot.
    return [k for k in GROUPS["synth"]() if k not in ("synth.fade", "synth.rate")]


def _preset(**overrides) -> dict:
    d = {k: REGISTRY[k].default for k in patch_ids()}
    d.update(overrides)
    return d


def fade_seconds(rate: float) -> float:
    """Rate 0..1 -> crossfade time (1 = fast)."""
    return 0.05 + (1.0 - rate) ** 2 * 6.0


# Slot 1 is the black init patch (turn up a V to start). The others are demos.
PRESETS = [
    _preset(),
    _preset(**{  # 2: drifting plasma bars
        "synth.bs": 0.8,
        "osc1.xfreq": 3.0, "osc1.xsync": 0.004, "osc1.yvol": 0.0, "osc1.h": 0.25, "osc1.v": 0.6,
        "osc2.xvol": 0.0, "osc2.yfreq": 2.0, "osc2.ysync": 0.003, "osc2.h": 0.6, "osc2.v": 0.4,
    }),
    _preset(**{  # 3: RGB grid, square X and triangle Y straight into the guns
        "synth.color": 1,
        "osc1.xwave": 1, "osc1.xfreq": 6.0, "osc1.xsync": 0.01, "osc1.yvol": 0.0, "osc1.h": 1.0, "osc1.range": 1,
        "osc2.ywave": 4, "osc2.yfreq": 5.0, "osc2.ysync": 0.005, "osc2.xvol": 0.0, "osc2.s": 1.0, "osc2.range": 1,
        "osc3.xfreq": 2.0, "osc3.xsync": 0.002, "osc3.yvol": 0.0, "osc3.v": 0.6, "osc3.range": 1,
    }),
    _preset(**{  # 4: chaotic Lorenz/Rössler bands with FM
        "synth.bh": 0.6, "synth.bs": 0.7,
        "osc1.xwave": 6, "osc1.xfreq": 1.2, "osc1.yvol": 0.0, "osc1.h": 0.5, "osc1.v": 0.8,
        "osc2.ywave": 7, "osc2.yfreq": 0.8, "osc2.xvol": 0.0, "osc2.h": 0.4, "osc2.v": 0.5, "osc2.fm": 0.5,
        "osc3.xfreq": 14.0, "osc3.yfreq": 10.0, "osc3.combine": 1, "osc3.h": 0.2, "osc3.v": 0.3,
    }),
    _preset(**{  # 5: slanted crawl - X freq just off a whole number
        "synth.bh": 0.8, "synth.bs": 0.9,
        "osc1.xfreq": 9.02, "osc1.yvol": 0.0, "osc1.h": 0.3, "osc1.v": 1.0, "osc1.range": 1,
        "osc2.xvol": 0.0, "osc2.ywave": 2, "osc2.yfreq": 1.0, "osc2.ysync": 0.01, "osc2.h": 0.7, "osc2.v": 0.3,
    }),
]


class PatchBank:
    def __init__(self):
        self.slots: list[dict] = [dict(p) for p in PRESETS]
        self.current = 0

    def store(self, state: ParamState):
        self.slots[self.current] = state.snapshot(patch_ids())

    def to_json(self) -> str:
        return json.dumps({"current": self.current, "slots": self.slots})

    def load_json(self, text: str):
        data = json.loads(text)
        ids = set(patch_ids())
        for i, slot in enumerate(data.get("slots", [])[:NUM_SLOTS]):
            base = dict(PRESETS[i])
            base.update({k: v for k, v in slot.items() if k in ids})
            self.slots[i] = base
        self.current = int(data.get("current", 0)) % NUM_SLOTS


class Morph:
    """Glides continuous params from their current values to a target dict."""

    def __init__(self):
        self.start: dict = {}
        self.target: dict = {}
        self.duration = 0.0
        self.elapsed = 0.0

    @property
    def active(self) -> bool:
        return bool(self.target)

    def begin(self, state: ParamState, target: dict, duration: float):
        # discrete switches jump right away; continuous ones glide
        jump = {k: v for k, v in target.items() if REGISTRY[k].kind != "float"}
        state.update(jump)
        glide = {k: v for k, v in target.items() if REGISTRY[k].kind == "float"}
        if duration <= 0:
            state.update(glide)
            self.target = {}
            return
        self.start = state.snapshot(glide)
        self.target = glide
        self.duration = duration
        self.elapsed = 0.0

    def cancel(self):
        self.target = {}

    def step(self, state: ParamState, dt: float):
        if not self.target:
            return
        self.elapsed += dt
        a = min(self.elapsed / self.duration, 1.0)
        a = a * a * (3 - 2 * a)  # ease in/out
        state.update({k: self.start[k] + (v - self.start[k]) * a for k, v in self.target.items()})
        if self.elapsed >= self.duration:
            self.target = {}


def switch(bank: PatchBank, morph: Morph, state: ParamState, index: int):
    """Store the live slot, then morph to slot `index`."""
    if morph.active:  # land the running morph first so no half-blend gets stored
        state.update(morph.target)
        morph.cancel()
    if index == bank.current:
        return
    bank.store(state)
    bank.current = index
    duration = fade_seconds(state["synth.rate"]) if state["synth.fade"] == 1 else 0.0
    morph.begin(state, bank.slots[index], duration)
