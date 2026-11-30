"""Render every Arabesque shape and Figure mode into one PNG. python tools/parts_sheet.py out.png"""
import sys

import cv2
import moderngl
import numpy as np

from bummyscope.params import SHAPES, ParamState
from bummyscope.renderer import Renderer

ctx = moderngl.create_standalone_context(require=330)
tiles = []
looks = [(f"ar {s}", {"ar1.online": 1, "ar1.form": i}) for i, s in enumerate(SHAPES)]
looks += [(f"ar {s} fill", {"ar1.online": 1, "ar1.form": i, "ar1.line_mode": 1, "ar1.color_mode": 1})
          for i, s in enumerate(SHAPES[:4])]
looks += [("fig sprite", {"fig1.online": 1, "fig1.size": 0.4}),
          ("fig pattern", {"fig1.online": 1, "fig1.mode": 1, "fig1.size": 0.2}),
          ("fig fractal", {"fig1.online": 1, "fig1.mode": 2, "fig1.size": 0.5}),
          ("ar+fig+synth", {"ar1.online": 1, "ar1.form": 3, "ar1.order": 7, "fig1.online": 1, "fig1.mode": 2,
                            "osc1.v": 0.3, "osc1.xfreq": 3, "osc1.yvol": 0, "osc1.h": 0.5})]
for name, look in looks:
    st = ParamState()
    st.update(look)
    r = Renderer(ctx, st)
    for i in range(20):
        r.render(i / 30)
    img = cv2.resize(r.read_output()[:, :, ::-1], (320, 240), interpolation=cv2.INTER_AREA)
    cv2.putText(img, name, (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
    tiles.append(img)
while len(tiles) % 4:
    tiles.append(np.zeros_like(tiles[0]))
cv2.imwrite(sys.argv[1], np.vstack([np.hstack(tiles[i:i + 4]) for i in range(0, len(tiles), 4)]))
