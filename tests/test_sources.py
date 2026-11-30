import time

import cv2
import numpy as np
import pytest

from bummyscope.sources import VideoSource, capture_backend, list_capture_devices


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    """60-frame 30fps clip whose frame index is encoded in pixel brightness."""
    path = tmp_path_factory.mktemp("v") / "clip.avi"
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 30, (64, 48))
    for i in range(60):
        w.write(np.full((48, 64, 3), i * 4, np.uint8))
    w.release()
    return str(path)


def wait_frame(src, after=-1, timeout=3.0):
    t = time.time()
    while time.time() - t < timeout:
        f, fid = src.latest()
        if f is not None and fid != after:
            return f, fid
        time.sleep(0.005)
    raise TimeoutError


def test_file_plays(video):
    s = VideoSource()
    assert s.open_file(video)
    assert s.kind == "file" and s.frame_count == 60 and s.fps == pytest.approx(30)
    f, fid = wait_frame(s)
    assert f.shape == (48, 64, 3)
    time.sleep(0.3)
    assert s.pos_frame > 3
    s.close()
    assert s.kind == "off" and s.latest()[0] is None


def test_file_loops_within_range(video):
    s = VideoSource()
    s.speed = 4.0
    s.loop_start, s.loop_end = 0.5, 0.6
    s.open_file(video)
    s.seek(0.5)
    seen = []
    t = time.time()
    while time.time() - t < 1.5:
        seen.append(s.pos_frame)
        time.sleep(0.01)
    s.close()
    assert max(seen) <= 37 and min(seen[20:]) >= 29


def test_pause_and_seek(video):
    s = VideoSource()
    s.open_file(video)
    wait_frame(s)
    s.paused = True
    time.sleep(0.1)
    s.seek(0.9)
    time.sleep(0.15)
    f, _ = s.latest()
    assert abs(float(f.mean()) - 53 * 4) < 12  # frame ~53 brightness
    p = s.pos_frame
    time.sleep(0.2)
    assert s.pos_frame == p
    s.close()


def test_no_loop_stops_at_end(video):
    s = VideoSource()
    s.loop = False
    s.speed = 4.0
    s.open_file(video)
    time.sleep(1.0)
    assert s.paused
    s.close()


def test_image_source(tmp_path):
    p = tmp_path / "a.png"
    cv2.imwrite(str(p), np.full((10, 20, 3), 200, np.uint8))
    s = VideoSource()
    assert s.open_file(str(p)) and s.kind == "image"
    assert s.latest()[0].shape == (10, 20, 3)


def test_bad_file(tmp_path):
    s = VideoSource()
    assert not s.open_file(str(tmp_path / "missing.mp4"))
    assert s.error


def test_backend_and_listing():
    assert isinstance(capture_backend(), int)
    devs = list_capture_devices()
    assert all(isinstance(i, int) and isinstance(n, str) for i, n in devs)


def test_engine_uploads_and_frame_skip(ctx, video):
    from bummyscope.engine import Engine
    eng = Engine(ctx)
    assert eng.open_file(0, video)
    assert eng.state["layer1.source"] == 1
    wait_frame(eng.sources[0])
    eng.tick(0)
    assert eng.renderer.layer_on[0]
    eng.state.set("layer1.play", 1)
    assert eng.sources[0].paused
    eng.state.set("layer1.position", 0.25)
    time.sleep(0.15)
    assert abs(eng.sources[0].pos_frame - 15) <= 1
    eng.state.set("layer1.source", 0)
    assert eng.sources[0].kind == "off"
    eng.tick(0)
    assert not eng.renderer.layer_on[0]
    eng.shutdown()


@pytest.mark.hardware
def test_real_capture_device():
    """Opens camera/capture card 0 for real. Run with:  pytest -m hardware"""
    s = VideoSource()
    if not s.open_capture(0):
        pytest.skip("no capture device")
    f, _ = wait_frame(s, timeout=5)
    assert f.ndim == 3 and f.shape[0] >= 240
    s.close()


def test_failed_stream_error_hides_credentials():
    s = VideoSource()
    assert not s.open_file("rtsp://admin:hunter2@127.0.0.1:1/none")
    assert "hunter2" not in s.error and "hunter2" not in s.name
    assert "***@127.0.0.1" in s.error
