# Learning video synthesis with Bummyscope

Each section is a concept, something to try in the app, and the file that implements it.

## 1. The raster: time is space

An analog video signal is one long voltage that sweeps the screen left to
right, top to bottom. A CRT turns voltage into brightness at whatever spot the
beam is on. So any audio-style oscillator plugged into a monitor makes a
picture, and *where* things appear depends on how the oscillator's frequency
relates to the scan rates.

* An oscillator that repeats N times per scanline makes N **vertical bars**.
  That is an "X oscillator" here.
* One that repeats N times per frame makes N **horizontal bars**: a "Y oscillator".
* A frequency slightly off a multiple makes the pattern **drift**. That is the
  Sync slider (phase += time * sync).

Try: osc 1, X Vol up, Y Vol 0, sweep X Freq. Then add Y Vol and switch
Combine to Multiply for a checkerboard.

Code: `shaders/synth.frag` (`osc()`), mirrored in NumPy in `oscillators.py`.

## 2. Waveforms

Each shape has a characteristic look on screen:

| Wave | Looks like |
|------|------------|
| Sine | soft gradients, "plasma" |
| Square | hard-edged bars and checkerboards |
| Ramp up / down | sawtooth gradients that wrap, a sense of direction |
| Triangle | symmetric gradients, mirrored bars |
| Noise | random stepped bands, VHS-ish texture |
| Lorenz / Rössler | chaotic attractors: wobbly, never-quite-repeating bands |

The two attractors are integrated once (Runge-Kutta 4) into a 4096-sample
lookup table that the shader reads like any other periodic wave
(`oscillators.attractor_lut()` and `wave()` in `shaders/common.glsl`).

## 3. Oscillators to color: the colorizer

Analog synths such as the Sandin Image Processor or the LZX modules send
oscillators into a **colorizer**. Here every oscillator has three bipolar
amounts (H, S, V) that add its signal onto a base color:

    color = base + osc1 * (h1, s1, v1) + osc2 * (h2, s2, v2) + osc3 * (h3, s3, v3)

In **HSV** mode, hue wraps around, so a strong H amount turns a ramp into a
rainbow. In **RGB** mode, each oscillator drives the red, green and blue guns
directly, the most literal "oscillator banks controlling RGB".

Range picks the polarity: -1..1 (bipolar), 0..1 (only adds), 0..-1 (only subtracts).

## 4. Modulation

* **Combine** chooses how X and Y mix: Add (plaid), Multiply (grids/dots),
  Max, Diff.
* **FM**: the previous oscillator's output is added to this oscillator's
  phase, which bends the straight bars into curves (osc 1 feeds 2, 2 feeds 3,
  3 feeds 1).
* **Audio**: the L input scales or sweeps the X oscillators, R the Y ones.

## 5. Keying and compositing

A **key** decides per pixel how opaque a layer is:

* **Luma key**: brightness above the threshold is kept.
* **Chroma key**: distance from the key color in the CbCr plane (color
  without brightness), the same idea broadcast keyers use. Spill pulls the
  key color out of edges.
* **HSV key**: distance in hue/sat/value, so it can key on brightness or
  saturation too.

Then **blend modes** combine the layer with what is under it: Add brightens,
Multiply darkens, Diff gives psychedelic inversions, Screen is a softer add.

**Flood** keeps the old pixels wherever the key is transparent, so a moving
subject paints across the screen.

Code: `shaders/layer.frag` and `blend()` in `shaders/common.glsl`.

## 6. Feedback

Point a camera at its own monitor and you get infinite tunnels. Here the last
output is fed back in, slightly zoomed, rotated, shifted and hue-shifted, then
combined with the new frame. Tiny transforms compound every frame.

Try: Extra > OpenGL Settings, Feedback 0.9, Zoom up a little, Rotation a
little, FB Hue a touch.

**Pixel Update Rate** < 1 means each pixel only refreshes with that
probability per frame, a dissolving slow-scan look.

Code: `shaders/feedback.frag`.

## 7. The display: why CRTs look like CRTs

* Pixel size with Rough / Smooth / Texture (round phosphor dots)
* Pixel mask: the RGB stripes of a shadow mask or aperture grille (A, AB,
  ABC, ABCB patterns, colors adjustable)
* Barrel: curved glass
* Blur, glow, vignette

Code: `shaders/display.frag`.

## Where to experiment in code

* Add a waveform: add a name to `WAVES` in `params.py`, a branch in
  `wave()` in `common.glsl` and in `oscillators.wave()`. The tests will check
  the two agree.
* Add a parameter: one `_p(...)` line in `params.py`, a uniform in the
  shader, one `_set` in `renderer.py`, one widget in the tab. MIDI learn,
  randomize and patch save/load then work automatically.
