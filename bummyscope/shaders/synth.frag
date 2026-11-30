// OSCILLATOR BANK -> COLOR, CRT-beam model.
//
// A CRT beam sweeps every pixel in order: left->right along a scanline, line
// after line, frame after frame.  Each oscillator runs continuously in TIME
// while the beam moves, so what you see depends on how its frequency relates
// to the scan:
//
//   X oscillator, freq in cycles per SCANLINE
//     whole number   -> every line starts at the same phase -> vertical bars
//     in between     -> each line starts a bit later -> bars slant and crawl
//   Y oscillator, freq in cycles per FRAME
//     whole number   -> horizontal bars that stand still
//     in between     -> bars roll; low values make the whole screen flash
//   X / Y Sync       -> phase offset added at every line / frame start, so the
//                       effective per-line (per-frame) step is freq + sync.
//                       Sync that cancels the fraction freezes the picture.
//
// Per-frame phase offsets are accumulated on the CPU in double precision
// (u_xframe / u_yframe) so long sessions never lose float precision.

uniform int   u_xwave[3], u_ywave[3], u_range[3], u_combine[3];
uniform float u_xfreq[3], u_yfreq[3], u_xvol[3], u_yvol[3];
uniform float u_xphase[3], u_yphase[3], u_xsync[3], u_ysync[3];
uniform float u_xframe[3], u_yframe[3];
uniform float u_fm[3];
uniform vec3  u_route[3];       // (H,S,V) or (R,G,B) sends per osc
uniform vec3  u_base;
uniform int   u_colorspace;     // 0 HSV, 1 RGB
uniform float u_master;

float osc(int i, float x, float row, float lines, float pm) {
    float xf = u_xfreq[i];
    float yf = u_yfreq[i];
    // X: each scanline advances the phase by (xf + sync) cycles. fract() of the
    // per-line term keeps float32 precise.
    float px = xf * x + fract((xf + u_xsync[i]) * row) + u_xframe[i] + u_xphase[i] + pm;
    // Y: position within the frame in frames.
    float py = yf * (row + x) / lines + u_yframe[i] + u_yphase[i] + pm;
    float wx = wave(u_xwave[i], px) * u_xvol[i];
    float wy = wave(u_ywave[i], py) * u_yvol[i];
    float o;
    int c = u_combine[i];
    if (c == 0) o = wx + wy;
    else if (c == 1) o = wx * wy;
    else if (c == 2) o = max(wx, wy);
    else o = abs(wx - wy);
    int r = u_range[i];
    if (r == 1) o = o * 0.5 + 0.5;
    else if (r == 2) o = -(o * 0.5 + 0.5);
    return o;
}

void main() {
    float lines = u_res.y;
    float row = floor((1.0 - uv.y) * lines);   // scanline index, top = 0
    float x = uv.x;                             // position along the line, 0..1
    // Unmodulated pass first so each oscillator can phase-modulate the next (1->2->3->1).
    float raw0 = osc(0, x, row, lines, 0.0);
    float raw1 = osc(1, x, row, lines, 0.0);
    float raw2 = osc(2, x, row, lines, 0.0);
    float o0 = u_fm[0] > 0.0 ? osc(0, x, row, lines, raw2 * u_fm[0]) : raw0;
    float o1 = u_fm[1] > 0.0 ? osc(1, x, row, lines, raw0 * u_fm[1]) : raw1;
    float o2 = u_fm[2] > 0.0 ? osc(2, x, row, lines, raw1 * u_fm[2]) : raw2;

    vec3 col = u_base + o0 * u_route[0] + o1 * u_route[1] + o2 * u_route[2];
    vec3 rgb = u_colorspace == 0
        ? hsv2rgb(vec3(fract(col.x), clamp(col.y, 0.0, 1.0), clamp(col.z, 0.0, 1.0)))
        : clamp(col, 0.0, 1.0);
    fragColor = vec4(rgb * u_master, 1.0);
}
