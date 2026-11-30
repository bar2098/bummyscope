"""GPU pipeline tests (headless OpenGL 3.3 core context)."""
import numpy as np
import pytest

from bummyscope import oscillators as osc
from bummyscope.params import BLEND_MODES, REGISTRY


def silence_synth(state, rgb=(0.0, 0.0, 0.0)):
    """Make the synth bus a flat color (RGB mode, no oscillators)."""
    for i in (1, 2, 3):
        state.set(f"osc{i}.xvol", 0)
        state.set(f"osc{i}.yvol", 0)
    state.set("synth.color", 1)
    state.set("synth.bh", rgb[0])
    state.set("synth.bs", rgb[1])
    state.set("synth.bv", rgb[2])


def comp(renderer):
    return renderer.read_texture(renderer.comp[0])[:, :, :3].astype(float) / 255


def synth_img(renderer):
    return renderer.read_texture(renderer.synth[0][0])[:, :, :3].astype(float) / 255


def solid(color_bgr, w=64, h=48):
    f = np.zeros((h, w, 3), np.uint8)
    f[:] = color_bgr
    return f


def test_init_patch_is_black(ctx, init_state):
    from bummyscope.renderer import Renderer
    r = Renderer(ctx, init_state)
    r.render(0)
    assert r.read_output().max() < 3


def test_turning_v_up_flashes(ctx, init_state):
    """First move on the init patch: raise V and the whole screen flashes frame to frame."""
    from bummyscope.renderer import Renderer
    r = Renderer(ctx, init_state)
    init_state.set("osc1.v", 1.0)
    means = []
    for i in range(12):
        r.render(i / 60)
        means.append(synth_img(r).mean())
    assert max(means) - min(means) > 0.15
    # ...and it's (nearly) uniform across the screen: no picture yet
    img = synth_img(r)
    assert img[:, :, :].std(axis=1).mean() < 0.02


def test_x_freq_makes_vertical_bars(ctx, init_state):
    from bummyscope.renderer import Renderer
    r = Renderer(ctx, init_state)
    init_state.update({"osc1.v": 1.0, "osc1.yvol": 0.0, "osc1.xfreq": 4.0})
    r.render(0)
    img = synth_img(r).mean(2)
    assert img.std(axis=1).mean() > 0.1          # varies across a line
    assert img.std(axis=0).mean() < 0.01         # identical lines: vertical bars
    a = img.copy()
    r.render(0)
    assert np.abs(synth_img(r).mean(2) - a).max() < 0.01  # whole number -> stands still


def test_fractional_x_freq_slants_and_sync_offsets(ctx, init_state):
    from bummyscope.renderer import Renderer
    r = Renderer(ctx, init_state)
    init_state.update({"osc1.v": 1.0, "osc1.yvol": 0.0, "osc1.xfreq": 4.1})
    r.render(0)
    assert synth_img(r).mean(2).std(axis=0).mean() > 0.05   # lines differ -> slanted
    init_state.set("osc1.xsync", 0.9)                         # 4.1 + 0.9 = 5 cycles/line
    r.render(0)
    assert synth_img(r).mean(2).std(axis=0).mean() < 0.01


def test_y_sync_freezes_rolling(ctx, init_state):
    from bummyscope.renderer import Renderer
    r = Renderer(ctx, init_state)
    init_state.update({"osc1.v": 1.0, "osc1.xvol": 0.0, "osc1.yfreq": 3.3})
    r.render(0)
    a = synth_img(r)
    r.render(0)
    assert np.abs(synth_img(r) - a).mean() > 0.05   # rolls
    init_state.set("osc1.ysync", 0.7)               # 3.3 + 0.7 = 4 per frame
    r.render(0)
    a = synth_img(r)
    r.render(0)
    assert np.abs(synth_img(r) - a).max() < 0.01


def test_default_render(renderer):
    renderer.render(0.5)
    img = renderer.read_output()
    assert img.shape == (960, 1280, 3)
    assert 10 < img.mean() < 250


@pytest.mark.parametrize("wave", [0, 1, 2, 3, 4, 6, 7])
@pytest.mark.parametrize("colorspace", [0, 1])
def test_gpu_matches_numpy_reference(renderer, state, wave, colorspace):
    state.set("synth.color", colorspace)
    state.set("osc1.xwave", wave)
    state.set("osc2.ywave", wave)
    state.set("osc1.xsync", 0.013)
    state.set("osc3.xvol", 0.5)
    state.set("osc3.combine", 1)
    state.set("osc3.v", 0.3)
    state.set("osc3.yvol", 1.0)
    for _ in range(7):
        renderer.render(0)
    xf, yf = renderer.xacc.copy(), renderer.yacc.copy()
    renderer.render(0, advance=False)
    gpu = synth_img(renderer)  # read_texture already returns top row first
    h, w = gpu.shape[:2]
    ref = osc.render_synth(state.values, w, h, xf, yf)
    err = np.abs(gpu - ref)
    assert err.mean() < 0.02, err.mean()
    if wave in (0, 4, 2, 3):
        assert np.percentile(err, 99) < 0.05


def test_noise_wave_is_noisy(renderer, state):
    silence_synth(state)
    state.set("synth.color", 1)
    state.set("osc1.xvol", 1)
    state.set("osc1.xwave", 5)
    state.set("osc1.xfreq", 16.5)
    state.set("osc1.range", 1)
    state.set("osc1.v", 1)
    state.set("osc1.h", 1)
    state.set("osc1.s", 1)
    renderer.render(0)
    row = synth_img(renderer)[100, :, 0]
    assert row.std() > 0.15


CHOICE_PARAMS = [p for p in REGISTRY.values()
                 if p.kind == "choice" and not p.id.startswith(("layer2", "layer3", "layer4", "layer5", "audio"))]


@pytest.mark.parametrize("pid", [p.id for p in CHOICE_PARAMS])
def test_every_choice_renders(renderer, state, pid, ctx):
    """Smoke test: every mode of every switch renders finite output and no GL error."""
    renderer.upload_frame(0, (np.random.default_rng(0).random((48, 64, 3)) * 255).astype(np.uint8))
    state.set("layer1.source", 1)
    for v in range(len(REGISTRY[pid].choices)):
        state.set(pid, v)
        renderer.render(0.3)
        assert ctx.error == "GL_NO_ERROR"
    img = renderer.read_output()
    assert np.isfinite(img).all()


EFFECTS = [
    {"sf.mode": 1, "sf.amount": 1.0}, {"sf.mode": 3, "sf.amount": 1.0}, {"sf.mode": 5, "sf.amount": 1.0},
    {"sl.mode": 1}, {"sl.mode": 2}, {"sl.mode": 3, "sl.bv": 1.0, "sl.blend": 1},
    {"dist.mode": 1, "dist.amount": 1}, {"dist.mode": 2, "dist.amount": 1}, {"dist.mode": 3, "dist.amount": 1},
    {"dist.mode": 6, "dist.amount": 1},
    {"pm.mode": 1}, {"pm.mode": 3}, {"pm.mode": 5}, {"pm.mode": 4, "pm.degrade": 0.8},
    {"gl.pixel_size": 12}, {"gl.pixel_size": 8, "gl.renderer": 1}, {"gl.pixel_size": 8, "gl.renderer": 2},
    {"gl.barrel": 1}, {"gl.blur": 1}, {"gl.glow": 1}, {"gl.vignette": 1}, {"gl.aa": 1, "gl.pixel_size": 5},
]


@pytest.mark.parametrize("fx", EFFECTS, ids=lambda d: ",".join(f"{k}={v}" for k, v in d.items()))
def test_effect_changes_image(renderer, state, fx):
    state.set("osc3.xvol", 1)  # busier base picture
    state.set("osc3.v", 0.5)
    renderer.render(1.0)
    base = renderer.read_output().astype(float)
    state.update(fx)
    renderer.render(1.0)
    out = renderer.read_output().astype(float)
    assert np.abs(out - base).mean() > 0.5, fx


def test_feedback_persists_and_decays(renderer, state):
    state.set("gl.feedback", 0.9)
    renderer.render(0)
    renderer.render(0)
    lit = renderer.read_output().mean()
    state.set("synth.master", 0.0)
    renderer.render(0)
    after1 = renderer.read_output().mean()
    for _ in range(40):
        renderer.render(0)
    after40 = renderer.read_output().mean()
    assert after1 > lit * 0.5
    assert after40 < after1 * 0.2


def test_feedback_off_is_immediate(renderer, state):
    renderer.render(0)
    state.set("synth.master", 0.0)
    renderer.render(0)
    assert renderer.read_output().mean() < 1


def test_update_rate_zero_freezes(renderer, state):
    renderer.render(0)
    renderer.render(0)
    frozen = renderer.read_output()
    state.set("gl.update_rate", 0.0)
    state.set("synth.bh", 0.5)
    state.set("osc1.xphase", 0.5)
    renderer.render(2)
    assert np.array_equal(renderer.read_output(), frozen)


def test_layer_replace_shows_source(renderer, state):
    silence_synth(state)
    renderer.upload_frame(0, solid((0, 0, 255)))  # BGR red
    state.set("layer1.source", 1)
    renderer.render(0)
    c = comp(renderer)[120, 160]
    assert c == pytest.approx([1, 0, 0], abs=0.02)


def test_chroma_key_removes_green_keeps_red(renderer, state):
    silence_synth(state, (0, 0, 1))  # blue background
    f = solid((0, 255, 0), 64, 48)
    f[:, 32:] = (0, 0, 255)  # right half red
    renderer.upload_frame(0, f)
    state.update({"layer1.source": 1, "layer1.key_mode": 2, "layer1.key_h": 1 / 3,
                  "layer1.key_s": 1, "layer1.key_v": 1, "layer1.key_thresh": 0.2, "layer1.key_soft": 0.05})
    renderer.render(0)
    img = comp(renderer)
    h, w = img.shape[:2]
    left, right = img[h // 2, w // 2 - 40], img[h // 2, w // 2 + 40]
    assert left == pytest.approx([0, 0, 1], abs=0.02)   # green keyed -> background shows
    assert right == pytest.approx([1, 0, 0], abs=0.02)  # red kept


def test_hsv_key_and_invert(renderer, state):
    silence_synth(state, (0, 0, 1))
    renderer.upload_frame(0, solid((0, 255, 0)))
    state.update({"layer1.source": 1, "layer1.key_mode": 3, "layer1.key_h": 1 / 3,
                  "layer1.key_s": 1, "layer1.key_v": 1, "layer1.key_thresh": 0.1})
    renderer.render(0)
    assert comp(renderer)[120, 160] == pytest.approx([0, 0, 1], abs=0.02)
    state.set("layer1.key_invert", 1)
    renderer.render(0)
    assert comp(renderer)[120, 160] == pytest.approx([0, 1, 0], abs=0.02)


def test_luma_key(renderer, state):
    silence_synth(state, (1, 0, 0))
    f = solid((20, 20, 20))
    f[:, 32:] = 240
    renderer.upload_frame(0, f)
    state.update({"layer1.source": 1, "layer1.key_mode": 1, "layer1.key_thresh": 0.5, "layer1.key_soft": 0.01})
    renderer.render(0)
    img = comp(renderer)
    h, w = img.shape[:2]
    assert img[h // 2, w // 2 - 40] == pytest.approx([1, 0, 0], abs=0.02)
    assert img[h // 2, w // 2 + 40] == pytest.approx([240 / 255] * 3, abs=0.02)


def _blend_ref(base, top, m):
    base, top = np.array(base), np.array(top)
    r = [top, base + top, base + 1 - top, abs(base - top), base * top, base - (1 - top), base - top,
         1 - (1 - base) * (1 - top), np.maximum(base, top), np.minimum(base, top),
         np.where(base < 0.5, 2 * base * top, 1 - 2 * (1 - base) * (1 - top))][m]
    return np.clip(r, 0, 1)


@pytest.mark.parametrize("mode", range(len(BLEND_MODES)))
def test_blend_modes(renderer, state, mode):
    base = (0.6, 0.2, 0.4)
    silence_synth(state, base)
    top_rgb = (0.3, 0.9, 0.5)
    bgr = tuple(int(round(c * 255)) for c in top_rgb[::-1])
    renderer.upload_frame(0, solid(bgr))
    state.update({"layer1.source": 1, "layer1.blend": mode, "layer1.volume": 1.0})
    renderer.render(0)
    expected = _blend_ref(base, np.array(bgr[::-1]) / 255, mode)
    assert comp(renderer)[120, 160] == pytest.approx(expected, abs=0.02)


def test_layer_volume_mixes(renderer, state):
    silence_synth(state, (0, 0, 0))
    renderer.upload_frame(0, solid((255, 255, 255)))
    state.update({"layer1.source": 1, "layer1.volume": 0.5})
    renderer.render(0)
    assert comp(renderer)[120, 160] == pytest.approx([0.5] * 3, abs=0.02)


def test_x_mirror(renderer, state):
    silence_synth(state)
    f = solid((0, 0, 255))
    f[:, 32:] = (255, 0, 0)  # left red, right blue
    renderer.upload_frame(0, f)
    state.update({"layer1.source": 1, "layer1.xmirror": 0.5})
    renderer.render(0)
    img = comp(renderer)
    h, w = img.shape[:2]
    assert img[h // 2, w // 2 + 60] == pytest.approx([1, 0, 0], abs=0.03)
    state.set("layer1.xmirror_side", 1)
    renderer.render(0)
    assert comp(renderer)[h // 2, w // 2 - 60] == pytest.approx([0, 0, 1], abs=0.03)


def test_geometry_scale_and_offscreen_transparent(renderer, state):
    silence_synth(state, (0, 1, 0))
    renderer.upload_frame(0, solid((0, 0, 255)))
    state.update({"layer1.source": 1, "layer1.scale": 0.3})
    renderer.render(0)
    img = comp(renderer)
    h, w = img.shape[:2]
    assert img[h // 2, w // 2] == pytest.approx([1, 0, 0], abs=0.02)
    assert img[5, 5] == pytest.approx([0, 1, 0], abs=0.02)  # outside the shrunk layer


@pytest.mark.parametrize("shape", range(4))
def test_bend_shapes_change_geometry(renderer, state, shape):
    silence_synth(state)
    f = (np.indices((48, 64)).sum(0) % 2 * 255).astype(np.uint8)
    renderer.upload_frame(0, np.repeat(f[:, :, None], 3, 2))
    state.update({"layer1.source": 1})
    renderer.render(0)
    a = comp(renderer)
    state.update({"layer1.bend": 1, "layer1.shape": shape, "layer1.hbend": 0.8, "layer1.vbend": 0.5})
    renderer.render(0)
    assert np.abs(comp(renderer) - a).mean() > 0.01


def test_flood_keeps_previous_where_keyed(renderer, state):
    silence_synth(state)
    renderer.upload_frame(0, solid((0, 0, 255)))
    state.update({"layer1.source": 1, "layer1.clear": 1, "layer1.key_mode": 2, "layer1.key_h": 1 / 3,
                  "layer1.key_s": 1, "layer1.key_v": 1, "layer1.key_thresh": 0.2})
    renderer.render(0)
    renderer.upload_frame(0, solid((0, 255, 0)))  # now all green -> fully keyed
    renderer.render(0)
    assert comp(renderer)[120, 160] == pytest.approx([1, 0, 0], abs=0.02)  # red persists
    state.set("layer1.clear", 0)
    renderer.render(0)
    assert comp(renderer)[120, 160] == pytest.approx([0, 0, 0], abs=0.02)


def test_four_layers_stack(renderer, state):
    silence_synth(state)
    # Add mode clamps then mixes by volume; keep sums < 1 so the math is linear.
    for n, bgr in enumerate([(0, 0, 255), (0, 255, 0), (255, 0, 0), (100, 100, 100), (0, 0, 0)]):
        renderer.upload_frame(n, solid(bgr))
        state.update({f"layer{n+1}.source": 1, f"layer{n+1}.blend": 1, f"layer{n+1}.volume": 0.25})
    renderer.render(0)
    assert comp(renderer)[120, 160] == pytest.approx([0.25 + 0.25 * 100 / 255] * 3, abs=0.02)


def test_resolution_switch(renderer, state):
    state.set("setup.res", 5)
    renderer.render(0)
    assert renderer.size == (1920, 1080) and renderer.read_output().shape == (1080, 1920, 3)
    state.set("setup.res", 0)
    renderer.render(0)
    assert renderer.size == (320, 240)


def test_fm_changes_pattern(renderer, state):
    renderer.render(0, advance=False)
    a = synth_img(renderer)
    state.set("osc2.fm", 1.0)
    renderer.render(0, advance=False)
    assert np.abs(synth_img(renderer) - a).mean() > 0.01
