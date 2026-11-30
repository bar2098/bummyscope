"""Render a grid of looks (synth + effects) to one PNG for eyeballing. python tools/contact_sheet.py out.png"""
import sys

import cv2
import moderngl
import numpy as np

from bummyscope.params import ParamState
from bummyscope.renderer import Renderer

LOOKS = {
    "default": {},
    "square+tri RGB": {"synth.color": 1, "osc1.xwave": 1, "osc1.xfreq": 6, "osc1.h": 1, "osc2.ywave": 4,
                       "osc2.yfreq": 5, "osc2.s": 1, "osc2.h": 0, "synth.bs": 0},
    "lorenz bars": {"osc1.xwave": 6, "osc1.xfreq": 1.5, "osc2.ywave": 7, "osc2.yfreq": 1},
    "noise + multiply": {"osc3.xwave": 5, "osc3.xvol": 1, "osc3.yvol": 1, "osc3.combine": 1, "osc3.xfreq": 9,
                         "osc3.yfreq": 7, "osc3.v": 1, "osc3.h": 0.6},
    "FM": {"osc2.fm": 1.0, "osc3.fm": 0.6, "osc3.xvol": 1, "osc3.v": 0.4, "osc3.xfreq": 20},
    "starfield Z": {"sf.mode": 3, "sf.amount": 0.8, "synth.master": 0.3},
    "scanlines": {"sl.mode": 1, "sl.amount": 120, "sl.size": 40},
    "scan B-wave": {"sl.mode": 4, "sl.bv": 1, "sl.blend": 1, "sl.amount": 60, "sl.bwave": 4, "sl.freq": 6},
    "dist A ripple": {"dist.mode": 1, "dist.amount": 0.8, "dist.radius": 0.4},
    "dist B swirl": {"dist.mode": 2, "dist.amount": 0.6, "dist.radius": 0.6},
    "dist C-R": {"dist.mode": 3, "dist.amount": 1, "dist.radius": 1},
    "dist D glitch": {"dist.mode": 6, "dist.amount": 1, "dist.radius": 0.3},
    "pixel mask ABC": {"pm.mode": 3, "pm.size": 3, "pm.vol": 1},
    "pixels + texture": {"gl.pixel_size": 10, "gl.renderer": 2},
    "barrel+blur+glow": {"gl.barrel": 0.8, "gl.blur": 0.5, "gl.glow": 0.6, "gl.vignette": 0.6},
    "feedback zoom": {"gl.feedback": 0.95, "gl.zoom": 0.8, "gl.rotation": 0.4, "gl.fb_hue": 0.05,
                      "osc1.xvol": 0.3, "osc2.yvol": 0.3},
}

ctx = moderngl.create_standalone_context(require=330)
tiles = []
for name, look in LOOKS.items():
    st = ParamState()
    st.update(look)
    r = Renderer(ctx, st)
    for i in range(40):
        r.render(i / 30)
    img = cv2.resize(r.read_output()[:, :, ::-1], (400, 300), interpolation=cv2.INTER_AREA)
    cv2.putText(img, name, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
    tiles.append(img)
rows = [np.hstack(tiles[i:i + 4]) for i in range(0, len(tiles), 4)]
cv2.imwrite(sys.argv[1], np.vstack(rows))
