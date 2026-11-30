import base64

import cv2
import numpy as np

from bummyscope.figure import MAX_FRAMES, MAX_SIZE, FigureModel
from bummyscope.sources import redact_url


def _png(w, h, color=(10, 20, 30)):
    img = np.full((h, w, 3), color, np.uint8)
    return base64.b64encode(cv2.imencode(".png", img)[1]).decode()


def test_roundtrip():
    a = FigureModel()
    a.alpha_color = (1, 2, 3)
    b = FigureModel()
    b.from_dict(a.to_dict())
    assert len(b.frames) == len(a.frames) and b.alpha_color == (1, 2, 3)
    assert all(np.array_equal(x, y) for x, y in zip(a.frames, b.frames))


def test_from_dict_rejects_bad_input():
    f = FigureModel()
    f.from_dict({"frames": [_png(40, 30), _png(500, 900), "!!notbase64!!", _png(0, 0) if False else ""],
                 "alpha": [999, -5, 7], "current": 99})
    sizes = {fr.shape for fr in f.frames}
    assert len(sizes) == 1                                # one common size
    h, w = f.frames[0].shape[:2]
    assert max(h, w) <= MAX_SIZE
    assert f.alpha_color == (255, 0, 7)
    assert 0 <= f.current < len(f.frames)


def test_from_dict_bad_types_keep_valid_state():
    f = FigureModel()
    n = len(f.frames)
    f.from_dict({"frames": "nope", "alpha": "xx", "current": "abc"})
    assert len(f.frames) == n and f.current == 0


def test_frame_count_capped():
    f = FigureModel()
    f.set_frames([np.zeros((4, 4, 3), np.uint8)] * (MAX_FRAMES + 50))
    assert len(f.frames) == MAX_FRAMES


def test_redact_url():
    assert redact_url("rtsp://admin:secret@10.0.0.5:554/stream") == "rtsp://***@10.0.0.5:554/stream"
    assert redact_url("http://cam.local/video") == "http://cam.local/video"
    assert redact_url("/Users/x/clip.mp4") == "/Users/x/clip.mp4"
    # parser-differential cases: never leak anything before the last '@'
    assert "secret" not in redact_url("rtsp://user:secret@evil@10.0.0.5/s")
    assert "p@ss" not in redact_url("rtsp://u:p@ss@host:554/x?y=1")
    assert "secret" not in redact_url("http://u:secret@host?q=a@b")
    assert redact_url("srt://host:9000?streamid=a@b") == "srt://host:9000?streamid=a@b"
