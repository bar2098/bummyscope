import numpy as np

from bummyscope.audio import AudioArms, AudioInput, analyze_block


def test_analyze_block():
    t = np.arange(1024) / 48000
    x = np.stack([0.5 * np.sin(2 * np.pi * 440 * t), 0.1 * np.sin(2 * np.pi * 8000 * t)], 1)
    rms, cent, spec = analyze_block(x)
    assert rms[0] > rms[1] * 3
    assert cent[1] > cent[0]
    assert spec.shape == (128, 2)


def test_unarmed_params_untouched(state):
    a = AudioInput()
    a.level[:] = 0.5
    before = state.snapshot()
    AudioArms().apply(state, a)
    assert state.snapshot() == before


def test_arm_follows_level_with_base_gain_change(state):
    a = AudioInput()
    arms = AudioArms()
    arms.arms["osc1.v"] = "l"
    arms.arms["gl.feedback"] = "r"
    state.update({"audio.l_base": 0.2, "audio.l_gain": 0.5, "audio.l_change": 1.0,
                  "audio.r_base": 0.9, "audio.r_gain": 0.5, "audio.r_change": -1.0})
    a.level[:] = 0.0
    for _ in range(10):
        arms.apply(state, a)
    assert state["osc1.v"] == 0.2 and state["gl.feedback"] == 0.9   # silence -> base
    a.level[:] = 0.2
    for _ in range(20):
        arms.apply(state, a)
    assert state["osc1.v"] > 0.5            # positive change pushes up
    assert state["gl.feedback"] < 0.6       # negative change pushes down


def test_frequency_mode_uses_centroid(state):
    a = AudioInput()
    arms = AudioArms()
    arms.arms["osc1.h"] = "l"
    state.update({"audio.l_mode": 1, "audio.l_gain": 0.25, "audio.l_change": 1.0})
    a.centroid[:] = 0.8
    for _ in range(20):
        arms.apply(state, a)
    assert state["osc1.h"] > 0.5
