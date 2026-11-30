import json
import random

import pytest

from bummyscope.params import GROUPS, REGISTRY, ParamState, remap_layer


def test_registry_defaults_in_range():
    assert len(REGISTRY) > 250
    for p in REGISTRY.values():
        assert p.min <= p.default <= p.max, p.id
        if p.kind == "choice":
            assert len(p.choices) >= 2, p.id


@pytest.mark.parametrize("pid", list(REGISTRY))
def test_norm_roundtrip(pid):
    p = REGISTRY[pid]
    for n in (0.0, 0.25, 0.5, 1.0):
        v = p.from_norm(n)
        assert p.min <= v <= p.max
        assert p.from_norm(p.to_norm(v)) == pytest.approx(v, abs=1e-6)


def test_clamp_and_types(state):
    state.set("osc1.xvol", 5.0)
    assert state["osc1.xvol"] == 1.0
    state.set("osc1.xwave", 99)
    assert state["osc1.xwave"] == 7 and isinstance(state["osc1.xwave"], int)
    state.set("osc1.xvol", float("nan"))
    assert state["osc1.xvol"] == REGISTRY["osc1.xvol"].default


def test_listeners_only_on_change(state):
    seen = []
    state.listen(lambda k, v: seen.append((k, v)))
    state.set("synth.master", 0.5)
    state.set("synth.master", 0.5)
    assert seen == [("synth.master", 0.5)]


def test_json_roundtrip(state):
    state.randomize(REGISTRY, random.Random(1))
    state.strings["layer1.path"] = "/tmp/x.mp4"
    text = state.to_json()
    other = ParamState()
    other.load_json(text)
    assert other.values == state.values
    assert other.strings["layer1.path"] == "/tmp/x.mp4"


def test_load_ignores_unknown_keys(state):
    state.load_json(json.dumps({"params": {"nope.nothing": 1, "synth.master": 0.25}}))
    assert state["synth.master"] == 0.25


def test_randomize_respects_flags_and_scope(state):
    before = state.snapshot()
    state.randomize(GROUPS["synth"](), random.Random(3))
    changed = {k for k in REGISTRY if state[k] != before[k]}
    assert changed and all(k.startswith(("synth.", "osc")) for k in changed)
    state.randomize(REGISTRY, random.Random(4))
    assert state["layer1.source"] == before["layer1.source"]  # never randomized


def test_remap_layer():
    d = {"layer2.x": 0.5, "layer2.blend": 3, "synth.master": 1}
    assert remap_layer(d, 2, 4) == {"layer4.x": 0.5, "layer4.blend": 3, "synth.master": 1}


def test_all_waveforms_everywhere():
    from bummyscope.params import WAVES
    assert len(WAVES) == 8
    for pid in ("osc1.xwave", "osc3.ywave", "sl.bwave"):
        assert REGISTRY[pid].choices == WAVES
