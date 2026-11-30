"""MIDI controller mapping with MIDI-learn.

Right-click any control -> "MIDI Learn", then wiggle a knob/fader/pad on the
controller.  The mapping (channel + CC/note -> param id) is stored and saved
to ~/.config/bummyscope/midi.json so it survives restarts.

The mapping logic (`MidiMapper`) is pure Python and unit-tested; `MidiPorts`
handles the actual hardware via mido + python-rtmidi (CoreMIDI on macOS,
ALSA on Linux).
"""
from __future__ import annotations

import json
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .params import REGISTRY, ParamState

CONFIG_DIR = Path.home() / ".config" / "bummyscope"
MIDI_FILE = CONFIG_DIR / "midi.json"


@dataclass(frozen=True)
class MidiKey:
    kind: str      # "cc" | "note" | "pitch"
    channel: int
    number: int

    def label(self) -> str:
        if self.kind == "pitch":
            return f"ch{self.channel + 1} PB"
        return f"ch{self.channel + 1} {self.kind.upper()} {self.number}"

    def to_str(self) -> str:
        return f"{self.kind}:{self.channel}:{self.number}"

    @staticmethod
    def from_str(s: str) -> "MidiKey":
        k, c, n = s.split(":")
        return MidiKey(k, int(c), int(n))


def key_and_value(msg) -> tuple[MidiKey, float] | None:
    """Normalise a mido message to (key, 0..1 value)."""
    t = msg.type
    if t == "control_change":
        return MidiKey("cc", msg.channel, msg.control), msg.value / 127.0
    if t == "note_on" and msg.velocity > 0:
        return MidiKey("note", msg.channel, msg.note), 1.0
    if t in ("note_off", "note_on"):
        return MidiKey("note", msg.channel, msg.note), 0.0
    if t == "pitchwheel":
        return MidiKey("pitch", msg.channel, 0), (msg.pitch + 8192) / 16383.0
    return None


class MidiMapper:
    """Maps incoming MIDI to params (and to named actions such as 'action.randomize')."""

    def __init__(self, state: ParamState, actions: dict[str, Callable[[], None]] | None = None):
        self.state = state
        self.actions = actions or {}
        self.map: dict[MidiKey, str] = {}
        self.learning: str | None = None
        self.on_change: list[Callable[[], None]] = []
        self.last_message = ""

    def _changed(self):
        for fn in self.on_change:
            fn()

    def learn(self, target: str | None):
        self.learning = target
        self._changed()

    def unmap(self, target: str):
        self.map = {k: v for k, v in self.map.items() if v != target}
        self._changed()

    def keys_for(self, target: str) -> list[MidiKey]:
        return [k for k, v in self.map.items() if v == target]

    def handle(self, msg) -> str | None:
        kv = key_and_value(msg)
        if kv is None:
            return None
        key, val = kv
        self.last_message = f"{key.label()} = {round(val * 127)}"
        if self.learning is not None:
            # note_off right after learning a pad shouldn't be learned separately
            if key.kind == "note" and val == 0.0:
                return None
            for k in [k for k, v in self.map.items() if v == self.learning]:
                del self.map[k]
            self.map[key] = self.learning
            target, self.learning = self.learning, None
            self._changed()
            return target
        target = self.map.get(key)
        if target is None:
            return None
        if target in self.actions:
            if val > 0.5 or key.kind == "cc" and val > 0:
                self.actions[target]()
            return target
        p = REGISTRY.get(target)
        if p is None:
            return None
        if key.kind == "note":
            if val == 0.0:
                return None  # act on press only
            if p.kind == "choice":
                # pads cycle through choices (e.g. waveform select)
                self.state.set(target, (self.state[target] + 1) % len(p.choices))
            else:
                # pads toggle between min and max
                self.state.set(target, p.max if self.state[target] <= (p.min + p.max) / 2 else p.min)
        else:
            self.state.set_norm(target, val)
        return target

    def to_json(self) -> str:
        return json.dumps({k.to_str(): v for k, v in self.map.items()}, indent=1)

    def load_json(self, text: str):
        self.map = {MidiKey.from_str(k): v for k, v in json.loads(text).items()}
        self._changed()

    def save(self, path: Path = MIDI_FILE):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.to_json())

    def load(self, path: Path = MIDI_FILE):
        if path.exists():
            try:
                self.load_json(path.read_text())
            except (ValueError, KeyError):
                pass


class MidiPorts:
    """Opens all (or selected) MIDI inputs; delivers messages via callback on mido's thread."""

    def __init__(self, callback: Callable):
        self.callback = callback
        self.ports = {}
        self.error = ""
        self._lock = threading.Lock()

    @staticmethod
    def probe_inputs(timeout=8.0) -> list[str] | None:
        """List MIDI inputs from a throwaway subprocess.

        python-rtmidi can abort the whole process with an uncatchable C++
        exception when the OS MIDI service refuses a client (seen on macOS as
        CoreMIDI error -304). Probing in a child process means a bad MIDI
        service can only kill the probe, never the running synth.
        Returns None if MIDI is unavailable.
        """
        code = "import json, mido; print(json.dumps(mido.get_input_names()))"
        try:
            r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired):
            return None
        if r.returncode != 0:
            return None
        try:
            names = json.loads(r.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            return None
        return [n for n in names if isinstance(n, str)]

    available_inputs = probe_inputs

    def open(self, names: list[str] | None = None):
        """Open the given inputs (default: all). Only touches rtmidi in-process if
        the probe succeeded and there is something to open."""
        self.close()
        available = self.probe_inputs()
        if available is None:
            self.error = "MIDI service unavailable"
            return []
        names = available if names is None else [n for n in names if n in available]
        if not names:
            return []
        import mido
        for name in names:
            try:
                self.ports[name] = mido.open_input(name, callback=self.callback)
            except Exception as e:
                self.error = f"{name}: {e}"
        return list(self.ports)

    def close(self):
        for p in self.ports.values():
            try:
                p.close()
            except Exception:
                pass
        self.ports = {}
