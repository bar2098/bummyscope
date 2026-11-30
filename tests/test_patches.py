import pytest

from bummyscope.params import ParamState
from bummyscope.patches import NUM_SLOTS, PRESETS, Morph, PatchBank, fade_seconds, patch_ids, switch


def test_five_slots_and_init_first():
    assert NUM_SLOTS == 5 and len(PRESETS) == 5
    assert all(PRESETS[0][f"osc{i}.v"] == 0 for i in (1, 2, 3))  # init patch is black
    assert "synth.fade" not in patch_ids() and "synth.rate" not in patch_ids()


def test_switch_instant_when_fade_off():
    s = ParamState()
    s.set("synth.fade", 0)
    bank, morph = PatchBank(), Morph()
    switch(bank, morph, s, 2)
    assert bank.current == 2 and not morph.active
    assert s.snapshot(patch_ids()) == pytest.approx(PRESETS[2])


def test_edits_are_kept_per_slot():
    s = ParamState()
    s.set("synth.fade", 0)
    bank, morph = PatchBank(), Morph()
    s.set("osc1.v", 0.77)            # edit slot 1
    switch(bank, morph, s, 3)
    assert s["osc1.v"] == PRESETS[3]["osc1.v"]
    switch(bank, morph, s, 0)
    assert s["osc1.v"] == 0.77       # came back


def test_fade_glides_continuous_and_jumps_switches():
    s = ParamState()
    s.update({"synth.fade": 1, "synth.rate": 0.5})
    bank, morph = PatchBank(), Morph()
    switch(bank, morph, s, 2)                    # slot 3 is RGB mode, osc1 square
    assert s["synth.color"] == 1 and s["osc1.xwave"] == 1  # switches land immediately
    target = PRESETS[2]["osc1.xfreq"]
    morph.step(s, fade_seconds(0.5) / 2)
    mid = s["osc1.xfreq"]
    assert 0 < mid < target
    morph.step(s, fade_seconds(0.5))
    assert s["osc1.xfreq"] == pytest.approx(target) and not morph.active


def test_switch_mid_fade_lands_first():
    s = ParamState()
    s.update({"synth.fade": 1, "synth.rate": 0.0})
    bank, morph = PatchBank(), Morph()
    switch(bank, morph, s, 1)
    morph.step(s, 0.1)
    switch(bank, morph, s, 1)  # same slot again: finish the fade, store nothing half-way
    assert s.snapshot(patch_ids()) == pytest.approx(PRESETS[1])


def test_rate_speed():
    assert fade_seconds(1.0) < 0.1 < 1.0 < fade_seconds(0.3)


def test_bank_json_roundtrip():
    bank = PatchBank()
    bank.slots[4]["osc2.h"] = 0.42
    bank.current = 4
    other = PatchBank()
    other.load_json(bank.to_json())
    assert other.current == 4 and other.slots[4]["osc2.h"] == 0.42
