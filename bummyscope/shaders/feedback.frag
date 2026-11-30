// VIDEO FEEDBACK: like pointing a camera at its own monitor. The previous
// output is zoomed/rotated/shifted slightly and recombined with the new frame,
// so small transforms compound into spirals, tunnels and trails.
uniform sampler2D u_cur, u_prev;
uniform float u_feedback, u_fb_hue, u_zoom, u_rotation, u_update_rate;
uniform vec2  u_dir;
uniform int   u_fb_mode;
uniform float u_frame;

void main() {
    vec3 cur = texture(u_cur, uv).rgb;
    vec3 old = texture(u_prev, uv).rgb;
    vec3 c = cur;
    if (u_feedback > 0.0) {
        float aspect = u_res.x / u_res.y;
        vec2 p = (uv - 0.5) * vec2(aspect, 1.0);
        p = rot2(p, u_rotation * 0.08) / (1.0 + u_zoom * 0.06);
        vec2 st = p / vec2(aspect, 1.0) + 0.5 - u_dir * 0.01;
        vec3 fb = texture(u_prev, st).rgb;
        if (u_fb_hue != 0.0) fb = hue_shift(fb, u_fb_hue);
        fb *= u_feedback;
        if (u_fb_mode == 0) c = max(cur, fb);
        else if (u_fb_mode == 1) c = mix(cur, fb / max(u_feedback, 1e-3), u_feedback);
        else if (u_fb_mode == 2) c = cur + fb * 0.5;
        else c = abs(cur - fb);
    }
    // Pixel update rate: each pixel only refreshes with this probability,
    // giving a dissolving, sample-and-hold "slow scan" look.
    if (u_update_rate < 1.0 && hash21(uv * u_res + fract(u_frame * 0.6180339) * 97.0) >= u_update_rate)
        c = old;
    fragColor = vec4(clamp(c, 0.0, 1.0), 1.0);
}
