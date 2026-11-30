import mido
import pytest

from bummyscope.midi import MidiKey, MidiMapper, key_and_value


@pytest.fixture
def mapper(state):
    calls = []
    m = MidiMapper(state, actions={"action.randomize": lambda: calls.append(1)})
    m.calls = calls
    return m


def cc(n, v, ch=0):
    return mido.Message("control_change", channel=ch, control=n, value=v)


def test_key_and_value():
    assert key_and_value(cc(7, 127)) == (MidiKey("cc", 0, 7), 1.0)
    assert key_and_value(mido.Message("note_on", note=60, velocity=0))[1] == 0.0
    assert key_and_value(mido.Message("pitchwheel", pitch=8191))[1] == pytest.approx(1.0)
    assert key_and_value(mido.Message("clock")) is None


def test_learn_then_control(mapper, state):
    mapper.learn("osc1.xvol")
    assert mapper.handle(cc(21, 10)) == "osc1.xvol"
    assert mapper.learning is None
    mapper.handle(cc(21, 127))
    assert state["osc1.xvol"] == 1.0
    mapper.handle(cc(21, 0))
    assert state["osc1.xvol"] == 0.0
    mapper.handle(cc(22, 127))  # unmapped CC does nothing
    assert state["osc1.xvol"] == 0.0


def test_exp_curve_and_bipolar(mapper, state):
    mapper.map[MidiKey("cc", 0, 1)] = "osc1.xfreq"
    mapper.map[MidiKey("cc", 0, 2)] = "osc1.h"
    mapper.handle(cc(1, 64))
    assert 4 < state["osc1.xfreq"] < 6  # exp curve: middle of knob ~ quarter of 0..20
    mapper.handle(cc(2, 0))
    assert state["osc1.h"] == 0.0
    mapper.map[MidiKey("cc", 0, 3)] = "audio.l_change"  # bipolar param
    mapper.handle(cc(3, 0))
    assert state["audio.l_change"] == -1.0


def test_cc_sweeps_choices(mapper, state):
    mapper.map[MidiKey("cc", 0, 5)] = "osc2.xwave"
    mapper.handle(cc(5, 127))
    assert state["osc2.xwave"] == 7
    mapper.handle(cc(5, 0))
    assert state["osc2.xwave"] == 0


def test_note_cycles_choice_and_toggles(mapper, state):
    mapper.learn("osc1.ywave")
    mapper.handle(mido.Message("note_on", note=36, velocity=100))
    mapper.handle(mido.Message("note_off", note=36))
    for expected in (1, 2):
        mapper.handle(mido.Message("note_on", note=36, velocity=100))
        mapper.handle(mido.Message("note_off", note=36))
        assert state["osc1.ywave"] == expected
    mapper.map[MidiKey("note", 0, 40)] = "synth.master"
    mapper.handle(mido.Message("note_on", note=40, velocity=1))
    assert state["synth.master"] == 0.0
    mapper.handle(mido.Message("note_on", note=40, velocity=1))
    assert state["synth.master"] == 1.0


def test_channels_are_distinct(mapper, state):
    mapper.map[MidiKey("cc", 1, 7)] = "synth.master"
    mapper.handle(cc(7, 0, ch=0))
    assert state["synth.master"] == 1.0
    mapper.handle(cc(7, 0, ch=1))
    assert state["synth.master"] == 0.0


def test_relearn_replaces(mapper):
    mapper.learn("osc1.xvol")
    mapper.handle(cc(1, 1))
    mapper.learn("osc1.xvol")
    mapper.handle(cc(2, 1))
    assert mapper.keys_for("osc1.xvol") == [MidiKey("cc", 0, 2)]
    mapper.unmap("osc1.xvol")
    assert mapper.keys_for("osc1.xvol") == []


def test_actions(mapper):
    mapper.learn("action.randomize")
    mapper.handle(mido.Message("note_on", note=50, velocity=90))
    mapper.handle(mido.Message("note_on", note=50, velocity=90))
    assert mapper.calls == [1]


def test_save_load(mapper, tmp_path, state):
    mapper.map[MidiKey("cc", 3, 74)] = "gl.feedback"
    mapper.map[MidiKey("pitch", 0, 0)] = "osc1.xfreq"
    path = tmp_path / "m.json"
    mapper.save(path)
    other = MidiMapper(state)
    other.load(path)
    assert other.map == mapper.map


def test_probe_runs_out_of_process(monkeypatch):
    from bummyscope.midi import MidiPorts
    names = MidiPorts.probe_inputs()
    assert names is None or isinstance(names, list)


def test_probe_survives_a_crashing_midi_service(monkeypatch):
    """If the child process aborts (as rtmidi does on CoreMIDI -304), we get None, not a crash."""
    import subprocess

    from bummyscope.midi import MidiPorts

    class Dead:
        returncode = -6
        stdout = ""

    monkeypatch.setattr(subprocess, "run", lambda *a, **k: Dead())
    assert MidiPorts.probe_inputs() is None
    ports = MidiPorts(lambda m: None)
    assert ports.open() == [] and "unavailable" in ports.error


def test_open_with_no_devices_creates_no_client(monkeypatch):
    import sys

    from bummyscope.midi import MidiPorts
    monkeypatch.setattr(MidiPorts, "probe_inputs", staticmethod(lambda timeout=8.0: []))
    monkeypatch.delitem(sys.modules, "mido", raising=False)
    assert MidiPorts(lambda m: None).open() == []
    assert "mido" not in sys.modules  # rtmidi never loaded in-process
