import numpy as np
import pytest

from bummyscope import oscillators as osc


@pytest.mark.parametrize("kind", range(8))
def test_waves_bounded(kind):
    p = np.linspace(-3, 3, 5000)
    w = osc.wave(kind, p)
    assert np.all(np.isfinite(w))
    assert w.min() >= -1.0001 and w.max() <= 1.0001
    assert w.std() > 0.1  # not flat


@pytest.mark.parametrize("kind", [0, 1, 2, 3, 4])
def test_periodic_waves_have_period_one(kind):
    p = np.linspace(0, 1, 101)[:-1] + 0.003
    assert np.allclose(osc.wave(kind, p), osc.wave(kind, p + 1), atol=1e-9)


def test_wave_shapes():
    assert osc.wave(0, np.array([0.25]))[0] == pytest.approx(1)
    assert osc.wave(1, np.array([0.1, 0.6])).tolist() == [1, -1]
    assert osc.wave(2, np.array([0.0, 0.5])).tolist() == pytest.approx([-1, 0])
    assert osc.wave(3, np.array([0.0])).tolist() == pytest.approx([1])
    assert osc.wave(4, np.array([0.0, 0.5])).tolist() == pytest.approx([-1, 1])


def test_ranges():
    v = np.array([-1.0, 0.0, 1.0])
    assert osc.apply_range(v, 0).tolist() == [-1, 0, 1]
    assert osc.apply_range(v, 1).tolist() == [0, 0.5, 1]
    assert osc.apply_range(v, 2).tolist() == [-0, -0.5, -1]


def test_attractor_lut_is_chaotic_and_normalized():
    lut = osc.attractor_lut()
    assert lut.shape == (osc.LUT_SIZE, 2) and lut.dtype == np.float32
    assert np.all(np.isfinite(lut))
    for c in range(2):
        col = lut[:, c]
        assert col.min() == pytest.approx(-1, abs=1e-5) and col.max() == pytest.approx(1, abs=1e-5)
        # a handful of irregular loops per cycle: wave-like, but no two loops alike
        crossings = np.flatnonzero(np.diff(np.sign(col)) != 0)
        assert 4 <= len(crossings) <= 200
        gaps = np.diff(crossings)
        assert gaps.std() / gaps.mean() > 0.05  # irregular spacing (a sine is exactly 0)


def test_lorenz_stays_on_attractor():
    traj = osc.lorenz(3000)
    assert np.all(np.abs(traj[:, 0]) < 30) and np.all(traj[:, 2] > 0)


def test_hsv_matches_colorsys():
    import colorsys
    h, s, v = np.random.default_rng(0).random((3, 50))
    ours = osc.hsv_to_rgb(h, s, v)
    ref = np.array([colorsys.hsv_to_rgb(*x) for x in zip(h, s, v)])
    assert np.allclose(ours, ref, atol=1e-6)
