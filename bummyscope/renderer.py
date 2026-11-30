"""GPU render pipeline - the same order as the tabs:

    Synthesizer -> Source 1..5 -> Arabesque 1..5 -> Figure 1..5 -> Distortion
      -> Feedback -> Display (CRT / pixel mask) -> out

Every layer is rendered to RGBA, passed through layer.frag (geometry, key,
mirrors, Clear/Flood) and then mixed onto the running picture by blend.frag.
Starfield and Scanlines are generators inserted after the stage chosen by
their Pos control (0 Synth, 1 Source, 2 Arabesque, 3 Figure, 4 top).

Every stage is a full-screen fragment shader rendering into a texture.  The
renderer only needs a moderngl Context, so it works inside the Qt app, in a
headless standalone context for tests, and on Linux/Mesa/NVIDIA unchanged.
"""
from __future__ import annotations

import colorsys
from pathlib import Path

import moderngl
import numpy as np

from .figure import FigureModel
from .oscillators import LUT_SIZE, attractor_lut, wave
from .params import NUM_LAYERS, NUM_OSC, NUM_PARTS, RESOLUTIONS, ParamState

SHADER_DIR = Path(__file__).parent / "shaders"


def parse_res(s: str) -> tuple[int, int]:
    w, h = s.split("x")
    return int(w), int(h)


class Renderer:
    def __init__(self, ctx: moderngl.Context, state: ParamState):
        self.ctx = ctx
        self.state = state
        self.frame_n = 0
        self.pm_shift = 0.0
        # Oscillator phase accumulators (cycles, float64) - see advance_oscillators().
        self.xacc = np.zeros(NUM_OSC)
        self.yacc = np.zeros(NUM_OSC)
        # Arabesque / Figure accumulators (integrated so knob moves never jump)
        self.ar_rot = np.zeros(NUM_PARTS)
        self.ar_rad = np.zeros(NUM_PARTS)
        self.ar_col = np.zeros((NUM_PARTS, 3))
        self.fig_lfo = np.zeros((NUM_PARTS, 3))
        self.fig_anim = np.zeros(NUM_PARTS)
        self.figures = [FigureModel() for _ in range(NUM_PARTS)]
        self._atlas: list = [None] * NUM_PARTS
        self._atlas_ver = [-1] * NUM_PARTS
        self._rng = np.random.default_rng(7)
        self._last_t: float | None = None
        vert = (SHADER_DIR / "fullscreen.vert").read_text()
        common = (SHADER_DIR / "common.glsl").read_text()
        self.progs: dict[str, moderngl.Program] = {}
        self.vaos: dict[str, moderngl.VertexArray] = {}
        for name in ("synth", "layer", "blend", "gen", "arabesque", "figure", "fx", "feedback", "display", "blit"):
            frag = "#version 330 core\n" + common + "\n" + (SHADER_DIR / f"{name}.frag").read_text()
            prog = ctx.program(vertex_shader=vert, fragment_shader=frag)
            self.progs[name] = prog
            self.vaos[name] = ctx.vertex_array(prog, [])

        self.lut = ctx.texture((LUT_SIZE, 1), 2, attractor_lut().tobytes(), dtype="f4")
        self.lut.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.lut.repeat_x = True

        self.src_tex: list[moderngl.Texture | None] = [None] * NUM_LAYERS
        self.src_aspect = [4 / 3] * NUM_LAYERS
        self.layer_on = [False] * NUM_LAYERS
        self.size = (0, 0)
        self.out_size = (0, 0)
        self._targets: list = []
        # Bound while targets are released on resize, so moderngl never tries to
        # restore a deleted framebuffer (GL_INVALID_OPERATION).
        self._safe_fbo = ctx.simple_framebuffer((1, 1))
        self.resize(*parse_res(RESOLUTIONS[int(state["setup.res"])]))

    # ------------------------------------------------------------------ targets
    def _target(self, size, mipmaps=False):
        tex = self.ctx.texture(size, 4)
        tex.filter = (moderngl.LINEAR_MIPMAP_LINEAR if mipmaps else moderngl.LINEAR, moderngl.LINEAR)
        tex.repeat_x = tex.repeat_y = False
        fbo = self.ctx.framebuffer([tex])
        fbo.clear(0, 0, 0, 1)
        if mipmaps:
            tex.build_mipmaps()
        self._targets.append((tex, fbo))
        return tex, fbo

    def resize(self, w: int, h: int):
        if (w, h) == self.size:
            return
        self._safe_fbo.use()
        for tex, fbo in self._targets:
            fbo.release()
            tex.release()
        self._targets = []
        self.size = (w, h)
        scale = 2 if w <= 960 else 1
        self.out_size = (w * scale, h * scale)
        self.synth = [self._target(self.size)]
        # per layer: [history, current] for Clear/Flood
        self.layers = [[self._target(self.size) for _ in range(2)] for _ in range(NUM_LAYERS)]
        self.ar_layers = [[self._target(self.size) for _ in range(2)] for _ in range(NUM_PARTS)]
        self.fig_layers = [[self._target(self.size) for _ in range(2)] for _ in range(NUM_PARTS)]
        self.ar_src = [self._target(self.size) for _ in range(NUM_PARTS)]
        self.fig_src = [self._target(self.size) for _ in range(NUM_PARTS)]
        for pair in self.layers + self.ar_layers + self.fig_layers:
            for _, fbo in pair:
                fbo.clear(0, 0, 0, 0)
        self.mix = [self._target(self.size) for _ in range(2)]
        self.comp = self.synth[0]
        self.fx = self._target(self.size)
        self.fb = [self._target(self.size, mipmaps=True) for _ in range(2)]
        self.out = self._target(self.out_size)
        self.output_texture = self.out[0]

    # ------------------------------------------------------------------ sources
    def upload_frame(self, n: int, frame: np.ndarray | None):
        """Upload a BGR uint8 frame (as OpenCV returns it) for layer n (0-based)."""
        if frame is None:
            self.layer_on[n] = False
            return
        h, w = frame.shape[:2]
        tex = self.src_tex[n]
        if tex is None or tex.size != (w, h):
            if tex is not None:
                tex.release()
            tex = self.ctx.texture((w, h), 3, alignment=1)
            tex.swizzle = "BGR1"  # OpenCV is BGR; let the GPU reorder for free
            tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
            self.src_tex[n] = tex
            self.src_aspect[n] = w / h
        tex.write(np.ascontiguousarray(frame).data)
        self.layer_on[n] = True

    def clear_layer(self, n: int):
        self.layer_on[n] = False
        for _, fbo in self.layers[n]:
            fbo.clear(0, 0, 0, 0)

    # ------------------------------------------------------------------ uniforms
    @staticmethod
    def _set(prog, name, value):
        if name in prog:
            prog[name].value = value

    def _common(self, prog, size, t):
        self._set(prog, "u_time", t)
        self._set(prog, "u_res", tuple(float(x) for x in size))
        if "u_lut" in prog:
            self.lut.use(7)
            prog["u_lut"].value = 7

    def _bind(self, prog, name, tex, unit):
        if name in prog:
            tex.use(unit)
            prog[name].value = unit

    # ------------------------------------------------------------------ render
    def advance_oscillators(self):
        """Advance every oscillator by exactly one frame of beam time.

        Like a real oscillator we integrate frequency, so turning a knob changes
        speed smoothly instead of jumping phase, and whole-number frequencies
        stand perfectly still regardless of frame timing.
        """
        v = self.state.values
        lines = self.size[1]
        for i in range(NUM_OSC):
            o = f"osc{i+1}."
            xf = v[o + "xfreq"]
            yf = v[o + "yfreq"]
            # one frame = `lines` scanlines of (freq + sync) cycles each; Y = one frame step
            self.xacc[i] = (self.xacc[i] + (xf + v[o + "xsync"]) * lines) % 1.0
            self.yacc[i] = (self.yacc[i] + yf + v[o + "ysync"]) % 1.0

    def render(self, t: float, advance=True):
        v = self.state.values
        res = parse_res(RESOLUTIONS[int(v["setup.res"])])
        self.resize(*res)
        self.frame_n += 1
        self.pm_shift += v["pm.offset"] * 0.05
        ctx = self.ctx
        ctx.disable(moderngl.BLEND | moderngl.DEPTH_TEST)

        # ---- synth
        p = self.progs["synth"]
        self._common(p, self.size, t)
        g = lambda k: [v[f"osc{i}.{k}"] for i in range(1, NUM_OSC + 1)]
        gi = lambda k: [int(x) for x in g(k)]
        for k in ("xfreq", "yfreq", "xvol", "yvol", "xphase", "yphase", "xsync", "ysync", "fm"):
            self._set(p, f"u_{k}", g(k))
        for k in ("xwave", "ywave", "range", "combine"):
            self._set(p, f"u_{k}", gi(k))
        self._set(p, "u_route", [(v[f"osc{i}.h"], v[f"osc{i}.s"], v[f"osc{i}.v"]) for i in range(1, NUM_OSC + 1)])
        self._set(p, "u_base", (v["synth.bh"], v["synth.bs"], v["synth.bv"]))
        self._set(p, "u_colorspace", int(v["synth.color"]))
        self._set(p, "u_master", v["synth.master"])
        self._set(p, "u_xframe", [float(a) for a in self.xacc])
        self._set(p, "u_yframe", [float(a) for a in self.yacc])
        if advance:
            self.advance_oscillators()
        cur = self.synth[0]
        cur[1].use()
        self.vaos["synth"].render(moderngl.TRIANGLES, vertices=3)

        self.synth_tex = cur[0]
        dt = 0.0 if self._last_t is None else min(max(t - self._last_t, 0.0), 0.1)
        self._last_t = t
        self._cur = self.synth_tex
        self._mix_i = 0
        self._generators(0, t)

        # ---- Source layers
        for n in range(NUM_LAYERS):
            if (self.layer_on[n] and self.src_tex[n] is not None and int(v[f"layer{n+1}.source"]) != 0
                    and v[f"layer{n+1}.online"] == 1):
                out = self._render_layer(f"layer{n+1}.", self.src_tex[n], self.src_aspect[n],
                                         self.layers[n], t, flip=True)
                self._blend(out, int(v[f"layer{n+1}.blend"]), v[f"layer{n+1}.volume"])
        self._generators(1, t)

        # ---- Arabesque parts
        for n in range(NUM_PARTS):
            a = f"ar{n+1}."
            if v[a + "online"] == 1:
                self._render_arabesque(n, t, dt)
                out = self._render_layer(a, self.ar_src[n][0], self.size[0] / self.size[1],
                                         self.ar_layers[n], t)
                self._blend(out, int(v[a + "blend"]), v[a + "volume"])
        self._generators(2, t)

        # ---- Figure parts
        for n in range(NUM_PARTS):
            f = f"fig{n+1}."
            if v[f + "online"] == 1:
                self._render_figure(n, t, dt)
                out = self._render_layer(f, self.fig_src[n][0], self.size[0] / self.size[1],
                                         self.fig_layers[n], t, own_position=True)
                self._blend(out, int(v[f + "blend"]), v[f + "volume"])
        self._generators(3, t)
        self.comp = (self._cur,)

        # ---- Distortion
        p = self.progs["fx"]
        self._common(p, self.size, t)
        self._bind(p, "u_src", self._cur, 0)
        self._set(p, "u_dist_mode", int(v["dist.mode"]))
        self._set(p, "u_dist_amount", v["dist.amount"])
        self._set(p, "u_dist_radius", v["dist.radius"])
        self._set(p, "u_dist_speed", v["dist.speed"])
        self._set(p, "u_dist_bend", (v["dist.hbend"], v["dist.vbend"]))
        self.fx[1].use()
        self.vaos["fx"].render(moderngl.TRIANGLES, vertices=3)
        self._cur = self.fx[0]
        self._generators(4, t)

        # ---- feedback
        p = self.progs["feedback"]
        self._common(p, self.size, t)
        prev, cur = self.fb[0], self.fb[1]
        self._bind(p, "u_cur", self._cur, 0)
        self._bind(p, "u_prev", prev[0], 1)
        self._set(p, "u_feedback", v["gl.feedback"])
        self._set(p, "u_fb_hue", v["gl.fb_hue"])
        self._set(p, "u_fb_mode", int(v["gl.fb_mode"]))
        self._set(p, "u_zoom", v["gl.zoom"])
        self._set(p, "u_rotation", v["gl.rotation"])
        self._set(p, "u_dir", (v["gl.xdir"], v["gl.ydir"]))
        self._set(p, "u_update_rate", v["gl.update_rate"])
        self._set(p, "u_frame", float(self.frame_n % 10000))
        cur[1].use()
        self.vaos["feedback"].render(moderngl.TRIANGLES, vertices=3)
        self.fb.reverse()
        frame_tex = cur[0]
        frame_tex.build_mipmaps()  # glow samples a blurry mip level

        # ---- display
        p = self.progs["display"]
        self._common(p, self.out_size, t)
        self._bind(p, "u_frame", frame_tex, 0)
        self._set(p, "u_src_res", tuple(float(x) for x in self.size))
        self._set(p, "u_pixel_size", v["gl.pixel_size"])
        self._set(p, "u_renderer", int(v["gl.renderer"]))
        self._set(p, "u_barrel", v["gl.barrel"])
        self._set(p, "u_blur", v["gl.blur"])
        self._set(p, "u_glow", v["gl.glow"])
        self._set(p, "u_vignette", v["gl.vignette"])
        self._set(p, "u_aa", int(v["gl.aa"]))
        self._set(p, "u_pm_mode", int(v["pm.mode"]))
        for c in "abc":
            self._set(p, f"u_pm_{c}", (v[f"pm.{c}r"], v[f"pm.{c}g"], v[f"pm.{c}b"]))
        self._set(p, "u_pm_vol", v["pm.vol"])
        self._set(p, "u_pm_degrade", v["pm.degrade"])
        self._set(p, "u_pm_size", float(v["pm.size"]))
        self._set(p, "u_pm_shift", self.pm_shift)
        self._set(p, "u_frame_n", float(self.frame_n % 10000))
        self.out[1].use()
        self.vaos["display"].render(moderngl.TRIANGLES, vertices=3)
        return self.output_texture

    # ------------------------------------------------------------------ chain helpers
    def _next_mix(self):
        tgt = self.mix[self._mix_i]
        self._mix_i ^= 1
        return tgt

    def _blend(self, top_tex, mode: int, amount: float):
        p = self.progs["blend"]
        tgt = self._next_mix()
        self._bind(p, "u_base", self._cur, 0)
        self._bind(p, "u_top", top_tex, 1)
        self._set(p, "u_mode", mode)
        self._set(p, "u_amount", float(amount))
        tgt[1].use()
        self.vaos["blend"].render(moderngl.TRIANGLES, vertices=3)
        self._cur = tgt[0]

    def _generators(self, stage: int, t: float):
        v = self.state.values
        if v["sf.mode"] != 0 and int(v["sf.pos"]) == stage:
            self._gen(0, t)
        if v["sl.mode"] != 0 and int(v["sl.pos"]) == stage:
            self._gen(1, t)

    def _gen(self, kind: int, t: float):
        v = self.state.values
        p = self.progs["gen"]
        self._common(p, self.size, t)
        tgt = self._next_mix()
        self._bind(p, "u_src", self._cur, 0)
        self._set(p, "u_gen", kind)
        self._set(p, "u_sf_mode", int(v["sf.mode"]))
        self._set(p, "u_sf_blend", int(v["sf.blend"]))
        self._set(p, "u_sf_sort", int(v["sf.sort"]))
        self._set(p, "u_sf_rgb", colorsys.hsv_to_rgb(v["sf.h"], v["sf.s"], v["sf.v"]))
        for k in ("vol", "speed", "amount", "depth"):
            self._set(p, f"u_sf_{k}", float(v[f"sf.{k}"]))
        self._set(p, "u_sl_mode", int(v["sl.mode"]))
        self._set(p, "u_sl_blend", int(v["sl.blend"]))
        self._set(p, "u_sl_bwave", int(v["sl.bwave"]))
        self._set(p, "u_sl_a", colorsys.hsv_to_rgb(v["sl.ah"], v["sl.as"], v["sl.av"]))
        self._set(p, "u_sl_b", colorsys.hsv_to_rgb(v["sl.bh"], v["sl.bs"], v["sl.bv"]))
        for k in ("vol", "amount", "size", "area", "freq", "center", "phase", "jitter", "bend", "scroll"):
            self._set(p, f"u_sl_{k}", float(v[f"sl.{k}"]))
        tgt[1].use()
        self.vaos["gen"].render(moderngl.TRIANGLES, vertices=3)
        self._cur = tgt[0]

    def _render_layer(self, prefix: str, src_tex, src_aspect: float, pair, t: float,
                      flip=False, own_position=False):
        """Geometry, keying, mirrors, color and Clear/Flood for any RGBA source."""
        v = self.state.values
        g = lambda k, d=0.0: v.get(prefix + k, d)
        p = self.progs["layer"]
        self._common(p, self.size, t)
        hist, cur = pair[0], pair[1]
        self._bind(p, "u_src", src_tex, 0)
        self._bind(p, "u_hist", hist[0], 1)
        self._set(p, "u_flip", 1 if flip else 0)
        self._set(p, "u_src_aspect", src_aspect)
        self._set(p, "u_dst_aspect", self.size[0] / self.size[1])
        if own_position:  # Figure places itself; the layer pass only bends/mirrors
            self._set(p, "u_pos", (0.0, 0.0))
            self._set(p, "u_scale", 1.0)
        else:
            self._set(p, "u_pos", (g("x"), g("y")))
            self._set(p, "u_scale", g("scale", 1.0))
        self._set(p, "u_rotate", g("rotate"))
        self._set(p, "u_bend", int(g("bend")))
        self._set(p, "u_shape", int(g("shape")))
        self._set(p, "u_heavy", int(g("weight")))
        self._set(p, "u_bendamt", (g("hbend"), g("vbend")))
        self._set(p, "u_xmirror", g("xmirror"))
        self._set(p, "u_ymirror", g("ymirror"))
        self._set(p, "u_xmirror_side", int(g("xmirror_side")))
        self._set(p, "u_ymirror_side", int(g("ymirror_side")))
        self._set(p, "u_key_mode", int(g("key_mode")))
        self._set(p, "u_key_hsv", (g("key_h"), g("key_s"), g("key_v")))
        self._set(p, "u_key_thresh", g("key_thresh"))
        self._set(p, "u_key_soft", g("key_soft"))
        self._set(p, "u_key_spill", g("key_spill"))
        self._set(p, "u_key_invert", int(g("key_invert")))
        self._set(p, "u_hue", g("hue"))
        self._set(p, "u_sat", g("sat", 1.0))
        self._set(p, "u_bright", g("bright", 1.0))
        self._set(p, "u_contrast", g("contrast", 1.0))
        self._set(p, "u_flood", int(g("clear")))
        cur[1].use()
        self.vaos["layer"].render(moderngl.TRIANGLES, vertices=3)
        pair.reverse()
        return cur[0]

    def _render_arabesque(self, n: int, t: float, dt: float):
        v = self.state.values
        a = f"ar{n+1}."
        if v[a + "rot_mode"] == 1:
            self.ar_rot[n] = (self.ar_rot[n] + v[a + "rot_speed"] * 0.5 * dt) % 1.0
        self.ar_rad[n] = (self.ar_rad[n] + v[a + "rad_speed"] * 0.5 * dt) % 1.0
        for i, c in enumerate("abc"):
            self.ar_col[n, i] = (self.ar_col[n, i] + v[a + f"{c}_freq"] * 0.25 * dt) % 1.0
        p = self.progs["arabesque"]
        self._common(p, self.size, t)
        for name, key in (("u_form", "form"), ("u_order", "order"), ("u_depth", "depth"), ("u_line", "line_mode"),
                          ("u_draw", "draw_mode"), ("u_colmode", "color_mode"), ("u_fx", "fx_mode"),
                          ("u_fy", "fy_mode"), ("u_fcomb", "fcomb")):
            self._set(p, name, int(v[a + key]))
        for name, key in (("u_inc", "increment"), ("u_rot_inc", "rot_inc"), ("u_rad_amt", "rad_amount"),
                          ("u_rad_inc", "rad_inc"), ("u_zoom", "zoom"), ("u_width", "width")):
            self._set(p, name, float(v[a + key]))
        self._set(p, "u_rot", float(self.ar_rot[n]))
        self._set(p, "u_rad", float(self.ar_rad[n]))
        self._set(p, "u_cvol", tuple(float(v[a + f"{c}_vol"]) for c in "abc"))
        self._set(p, "u_cfreq", tuple(float(v[a + f"{c}_freq"]) for c in "abc"))
        self._set(p, "u_cbase", tuple(float(v[a + f"{c}_base"]) for c in "abc"))
        self._set(p, "u_cphase", tuple(float(v[a + f"{c}_phase"]) for c in "abc"))
        self._set(p, "u_cwave", tuple(int(v[a + f"{c}_wave"]) for c in "abc"))
        self._set(p, "u_ccycle", tuple(float(x) for x in self.ar_col[n]))
        tgt = self.ar_src[n]
        tgt[1].use()
        tgt[1].clear(0, 0, 0, 0)
        self.vaos["arabesque"].render(moderngl.TRIANGLES, vertices=3)

    def _upload_atlas(self, n: int):
        fig = self.figures[n]
        if self._atlas_ver[n] == fig.version and self._atlas[n] is not None:
            return
        strip = np.ascontiguousarray(np.concatenate(fig.frames, axis=1))
        h, w = strip.shape[:2]
        tex = self._atlas[n]
        if tex is None or tex.size != (w, h):
            if tex is not None:
                tex.release()
            tex = self.ctx.texture((w, h), 3, alignment=1)
            tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
            self._atlas[n] = tex
        tex.write(strip.data)
        self._atlas_ver[n] = fig.version

    def figure_frame_index(self, n: int) -> int:
        fig = self.figures[n]
        count = len(fig.frames)
        pos = int(self.fig_anim[n])
        mode = int(self.state.values[f"fig{n+1}.anim_mode"])
        if count == 1:
            return 0
        if mode == 0:
            return pos % count
        if mode == 1:
            return count - 1 - pos % count
        period = 2 * count - 2
        k = pos % period
        return k if k < count else period - k

    def _render_figure(self, n: int, t: float, dt: float):
        v = self.state.values
        f = f"fig{n+1}."
        fig = self.figures[n]
        self._upload_atlas(n)
        self.fig_anim[n] += v[f + "anim_rate"] * dt
        lfo = []
        for i, name in enumerate(("xlfo", "ylfo", "slfo")):
            self.fig_lfo[n, i] = (self.fig_lfo[n, i] + v[f + f"{name}_freq"] * dt) % 1.0
            val = float(wave(int(v[f + f"{name}_wave"]), np.array([self.fig_lfo[n, i] + v[f + f"{name}_phase"]]))[0])
            val = val * v[f + f"{name}_amount"]
            val += (self._rng.random() - 0.5) * v[f + f"{name}_rand"]
            lfo.append(val)
        p = self.progs["figure"]
        self._common(p, self.size, t)
        self._bind(p, "u_atlas", self._atlas[n], 0)
        self._set(p, "u_mode", int(v[f + "mode"]))
        self._set(p, "u_frame", self.figure_frame_index(n))
        self._set(p, "u_nframes", len(fig.frames))
        self._set(p, "u_fsize", tuple(float(x) for x in fig.size))
        self._set(p, "u_pos", (v[f + "x"] + lfo[0], v[f + "y"] + lfo[1]))
        self._set(p, "u_size", max(0.005, v[f + "size"] * v[f + "scale"] * (1.0 + lfo[2])))
        self._set(p, "u_alpha_rgb", tuple(c / 255.0 for c in fig.alpha_color))
        self._set(p, "u_threshold", v[f + "threshold"])
        tgt = self.fig_src[n]
        tgt[1].use()
        tgt[1].clear(0, 0, 0, 0)
        self.vaos["figure"].render(moderngl.TRIANGLES, vertices=3)

    def clear_part(self, kind: str, n: int):
        pairs = self.ar_layers if kind == "ar" else self.fig_layers
        for _, fbo in pairs[n]:
            fbo.clear(0, 0, 0, 0)

    # ------------------------------------------------------------------ output
    def read_output(self) -> np.ndarray:
        """Final frame as (h, w, 3) uint8 RGB, top row first."""
        w, h = self.out_size
        data = self.output_texture.read()
        img = np.frombuffer(data, np.uint8).reshape(h, w, 4)[::-1, :, :3]
        return np.ascontiguousarray(img)

    def read_texture(self, tex) -> np.ndarray:
        w, h = tex.size
        return np.frombuffer(tex.read(), np.uint8).reshape(h, w, 4)[::-1]

    def blit(self, tex, viewport_w: int, viewport_h: int):
        """Draw `tex` letterboxed into the currently bound framebuffer."""
        p = self.progs["blit"]
        tw, th = tex.size
        sa, va = tw / th, viewport_w / max(viewport_h, 1)
        scale = (sa / va, 1.0) if sa < va else (1.0, va / sa)
        self._bind(p, "u_tex", tex, 0)
        self._set(p, "u_scale", scale)
        self.vaos["blit"].render(moderngl.TRIANGLES, vertices=3)
