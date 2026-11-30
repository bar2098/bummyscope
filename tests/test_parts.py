"""Arabesque (recursive shapes) and Figure (sprite engine) rendering."""
import numpy as np
import pytest

from bummyscope.params import REGISTRY, SHAPES


def comp(r):
    return r.read_texture(r.comp[0])[:, :, :3].astype(float) / 255


def black_synth(state):
    for i in (1, 2, 3):
        state.update({f"osc{i}.v": 0, f"osc{i}.h": 0, f"osc{i}.s": 0})
    state.update({"synth.bv": 0})


@pytest.mark.parametrize("form", range(len(SHAPES)))
@pytest.mark.parametrize("line", [0, 1])
def test_every_arabesque_shape_draws(renderer, state, ctx, form, line):
    black_synth(state)
    state.update({"ar1.online": 1, "ar1.form": form, "ar1.line_mode": line, "ar1.blend": 0})
    for i in range(3):
        renderer.render(i / 30)
    assert ctx.error == "GL_NO_ERROR"
    img = comp(renderer)
    cover = (img.sum(2) > 0.05).mean()
    assert 0.002 < cover < 0.98, (SHAPES[form], cover)


def test_arabesque_offline_draws_nothing(renderer, state):
    black_synth(state)
    renderer.render(0)
    assert comp(renderer).max() < 0.02


def test_arabesque_rotates_over_time(renderer, state):
    black_synth(state)
    state.update({"ar1.online": 1, "ar1.form": 1, "ar1.rot_speed": 1.0})
    renderer.render(0.0)
    a = comp(renderer)
    renderer.render(0.1)
    renderer.render(0.2)
    assert np.abs(comp(renderer) - a).mean() > 0.002


def test_arabesque_still_mode_and_depth(renderer, state):
    black_synth(state)
    state.update({"ar1.online": 1, "ar1.form": 0, "ar1.rot_mode": 0, "ar1.rad_speed": 0, "ar1.depth": 2})
    renderer.render(0.0)
    few = (comp(renderer).sum(2) > 0.05).mean()
    state.set("ar1.depth", 30)
    renderer.render(0.0)
    many = (comp(renderer).sum(2) > 0.05).mean()
    assert many > few * 3


@pytest.mark.parametrize("comb", range(4))
@pytest.mark.parametrize("fx", [0, 1])
def test_function_modes(renderer, state, comb, fx):
    black_synth(state)
    state.update({"ar1.online": 1, "ar1.form": 7, "ar1.fcomb": comb, "ar1.fx_mode": fx, "ar1.fy_mode": 1 - fx})
    renderer.render(0.3)
    assert (comp(renderer).sum(2) > 0.05).mean() > 0.002


def test_five_arabesque_parts_stack(renderer, state):
    black_synth(state)
    covers = []
    for n in range(1, 6):
        state.update({f"ar{n}.online": 1, f"ar{n}.form": 0, f"ar{n}.x": -0.8 + 0.4 * (n - 1)})
        renderer.render(0)
        covers.append((comp(renderer).sum(2) > 0.05).mean())
    assert all(b > a for a, b in zip(covers, covers[1:]))


# ---------------------------------------------------------------- figure
def test_figure_sprite_draws_at_position(renderer, state):
    black_synth(state)
    state.update({"fig1.online": 1, "fig1.size": 0.2, "fig1.x": 0.5, "fig1.y": 0.0, "fig1.blend": 0})
    renderer.render(0)
    img = comp(renderer)
    h, w = img.shape[:2]
    right, left = img[:, w // 2:].sum(), img[:, : w // 2].sum()
    assert right > 50 and left < right * 0.01


def test_figure_alpha_color_is_transparent(renderer, state):
    black_synth(state)
    state.update({"synth.bv": 1.0, "synth.bs": 0.0})  # white background
    fig = renderer.figures[0]
    fig.frames = [np.zeros((8, 8, 3), np.uint8)]
    fig.frames[0][2:6, 2:6] = (255, 0, 0)
    fig.alpha_color = (0, 0, 0)
    fig.touch()
    state.update({"fig1.online": 1, "fig1.size": 0.5, "fig1.blend": 0})
    renderer.render(0)
    img = comp(renderer)
    h, w = img.shape[:2]
    assert img[h // 2, w // 2] == pytest.approx([1, 0, 0], abs=0.02)        # sprite center red
    assert img[h // 2 - int(h * 0.4), w // 2] == pytest.approx([1, 1, 1], abs=0.02)  # alpha area shows bg


@pytest.mark.parametrize("mode", [1, 2])
def test_pattern_and_fractal_fill_screen(renderer, state, mode):
    black_synth(state)
    state.update({"fig1.online": 1, "fig1.mode": mode, "fig1.size": 0.15})
    renderer.render(0)
    img = comp(renderer)
    h, w = img.shape[:2]
    quads = [img[: h // 2, : w // 2], img[: h // 2, w // 2:], img[h // 2:, : w // 2], img[h // 2:, w // 2:]]
    assert all(q.sum() > 10 for q in quads)


def test_animation_modes(renderer, state):
    fig = renderer.figures[0]
    assert len(fig.frames) == 4
    state.set("fig1.anim_mode", 0)
    seq = []
    for k in range(6):
        renderer.fig_anim[0] = k
        seq.append(renderer.figure_frame_index(0))
    assert seq == [0, 1, 2, 3, 0, 1]
    state.set("fig1.anim_mode", 1)
    renderer.fig_anim[0] = 0
    assert renderer.figure_frame_index(0) == 3
    state.set("fig1.anim_mode", 2)
    seq = []
    for k in range(8):
        renderer.fig_anim[0] = k
        seq.append(renderer.figure_frame_index(0))
    assert seq == [0, 1, 2, 3, 2, 1, 0, 1]


def test_figure_lfo_moves_sprite(renderer, state):
    black_synth(state)
    state.update({"fig1.online": 1, "fig1.xlfo_amount": 0.8, "fig1.xlfo_freq": 2.0})
    renderer.render(0.0)
    a = comp(renderer)
    renderer.render(0.05)
    renderer.render(0.1)
    assert np.abs(comp(renderer) - a).mean() > 0.001


def test_figure_edit_reuploads(renderer, state):
    black_synth(state)
    state.update({"fig1.online": 1, "fig1.size": 0.5, "fig1.anim_rate": 0.0})
    renderer.render(0)
    a = comp(renderer).sum()
    fig = renderer.figures[0]
    fig.frames[fig.current][:] = (255, 255, 255)
    fig.touch()
    renderer.render(0)
    assert comp(renderer).sum() > a * 1.5


@pytest.mark.parametrize("pid", [p.id for p in REGISTRY.values() if p.kind == "choice"
                                 and p.id.startswith(("ar1.", "fig1."))])
def test_every_part_switch_renders(renderer, state, ctx, pid):
    state.update({"ar1.online": 1, "fig1.online": 1})
    for val in range(len(REGISTRY[pid].choices)):
        state.set(pid, val)
        renderer.render(0.2)
        assert ctx.error == "GL_NO_ERROR"


@pytest.mark.parametrize("pos", range(5))
def test_generator_pipeline_positions(renderer, state, pos):
    black_synth(state)
    fig = renderer.figures[0]
    fig.frames = [np.full((8, 8, 3), (255, 0, 0), np.uint8)]  # fully opaque red tile
    fig.touch()
    state.update({"fig1.online": 1, "fig1.mode": 1, "fig1.blend": 0, "sl.mode": 1, "sl.pos": pos,
                  "sl.blend": 0, "sl.av": 1.0, "sl.vol": 1.0, "sl.size": 50})
    renderer.render(0)
    img = comp(renderer) if pos < 4 else renderer.read_texture(renderer._cur)[:, :, :3] / 255
    # Below the figure stage the opaque pattern covers the lines; at/after it they show.
    white_rows = (img.min(axis=(1, 2)) > 0.9).mean()
    if pos < 3:
        assert white_rows < 0.05
    else:
        assert white_rows > 0.2
