# Bummyscope

A real-time video synthesizer: three oscillator banks drive color, four video
layers (capture cards, webcams, video files, images) are keyed and composited
on top, and a chain of GPU shaders adds starfields, scanlines, distortion,
feedback and CRT emulation. Every control can be MIDI-mapped.

Python + Qt (PySide6) + OpenGL 3.3 core (moderngl). Runs on macOS and Linux.

## Run

    ./run.sh                 # creates .venv on first run, then launches (control + output window)
    ./run.sh --fullscreen    # fullscreen output on the last screen (external display)
    ./run.sh --fresh         # ignore the saved session
    ./run.sh --selftest      # headless GPU check, prints the GL renderer

## Using it

* **Synthesizer**: Master, Fade (phosphor trails) + Rate, base color BH/BS/BV
  (or BR/BG/BB in RGB mode). Three oscillators, each with an X (horizontal) and
  Y (vertical) part: Freq, Vol, Phase, Wave (Sine, Square, Ramp up, Ramp down,
  Triangle, Noise, Lorenz, Rossler), Range, Sync (drift speed), Combine
  (Add/Multiply/Max/Diff), FM (phase-mod from the previous oscillator) and H/S/V
  routing amounts.
* **Source**: click a thumbnail to pick layer 1-4. Load a file or pick a
  capture device and press Open Capture. Alpha = keying (Luma, Chroma with
  spill suppression, HSV), Geometry (position, scale, rotate, bend with
  Square/Lens/Sphere/Twist shapes), Presentation (mirrors, 11 blend modes,
  volume), Updating (Play/Pause, Clear/Flood, Frame Skip, color adjust) and
  File Playback (scrub, loop start/end, speed).
* **Extra**: Starfield, Scanlines, Distortion, Pixel Mask, Output (window,
  fullscreen, record to ~/Movies, snapshot to ~/Pictures), Audio reactivity
  (L drives X oscillators, R drives Y) and OpenGL settings (pixel update rate,
  feedback with zoom/rotation/direction/hue, pixel size, renderer, barrel,
  blur, glow, vignette, AA).
* **Settings** (bottom right, or Ctrl+,): choose MIDI controllers, view/remove
  mappings, audio input device, render resolution, fullscreen screen.

Right-click any control: **MIDI Learn**, clear mapping, reset. Double-click
resets too; Shift-drag knobs for fine control. Mapped controls show a dot.
Pads cycle choices / toggle; CCs sweep. The Randomize button can be MIDI
learned as well. Mappings save to `~/.config/bummyscope/midi.json`, the last
session to `~/.config/bummyscope/session.json`.

Shortcuts: Ctrl+R randomize (current tab), Ctrl+C / Ctrl+V copy/paste the
current tab's settings (layers paste across layers), Ctrl+O / Ctrl+S
import/export patch, Ctrl+1..3 tabs, Ctrl+F fullscreen output. In the output
window: double-click or F toggles fullscreen, Esc leaves it.

## Tests

    .venv/bin/python -m pytest            # ~440 tests, headless GL
    .venv/bin/python -m pytest -m hardware  # also opens capture device 0

The GPU oscillators are checked pixel-for-pixel against the NumPy reference in
`bummyscope/oscillators.py`; every switch position of every shader is rendered
and checked for GL errors; keying, blend math, mirrors, flood, feedback, file
playback/looping, MIDI learn and the UI widgets all have tests.

`tools/screenshot.py OUT_DIR` launches the real app and screenshots each tab;
`tools/contact_sheet.py out.png` renders a grid of looks.

## Linux deployment (hardware accelerated)

Nothing is macOS-specific. The renderer is plain OpenGL 3.3 core, capture
uses V4L2 on Linux, MIDI uses ALSA, audio uses PortAudio.

    # Debian/Ubuntu
    sudo apt install python3-venv libgl1 libegl1 libxkbcommon-x11-0 libxcb-cursor0 \
         libportaudio2 libasound2 v4l-utils
    sudo usermod -aG video,audio $USER      # capture + MIDI access, then re-login
    ./run.sh --selftest                     # must NOT say llvmpipe

* **GPU driver**: NVIDIA needs the proprietary driver; Intel/AMD use Mesa
  (already hardware accelerated). If `--selftest` reports `llvmpipe` you are
  on software rendering.
* **Capture cards**: list them with `v4l2-ctl --list-devices`. Many cards
  create two /dev/video nodes; use the first. MJPG is requested
  automatically so USB cards reach 720p/1080p at full frame rate.
* **Hardware video decode**: the pip `opencv-python` wheel decodes in
  software on Linux (fine for 1080p on most CPUs; all effects still run on the
  GPU). For VAAPI/NVDEC decode, use a distro OpenCV built with
  GStreamer/FFmpeg hw support: `sudo apt install python3-opencv`, create the
  venv with `--system-site-packages`, and remove `opencv-python` from it.
  The app already requests `CAP_PROP_HW_ACCELERATION` and uses it when
  available.
* **Wayland**: works through Qt; if the output window misbehaves, run with
  `QT_QPA_PLATFORM=xcb`.
* **Headless / kiosk**: run under X with `./run.sh --fullscreen` from your
  session autostart.

## Layout of the code

    bummyscope/params.py       every parameter (ids, ranges, defaults) - single source of truth
    bummyscope/oscillators.py  NumPy reference of the oscillators + Lorenz/Rossler tables
    bummyscope/shaders/        GLSL: synth, layer (keying/geometry), composite, fx, feedback, display
    bummyscope/renderer.py     the GPU pipeline
    bummyscope/engine.py       ties params, sources, audio and renderer together per frame
    bummyscope/sources.py      threaded capture-card / file / image decoding
    bummyscope/midi.py         MIDI learn + mapping
    bummyscope/ui/             Qt widgets and windows

See LEARN.md for how video synthesis works and where each idea lives in the code.
