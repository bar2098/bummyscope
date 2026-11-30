// GENERATORS: starfield (u_gen 0) or scanlines (u_gen 1) blended over the
// running mix. Drawn at the pipeline position chosen by their Pos control.
uniform sampler2D u_src;
uniform int u_gen;
uniform int   u_sf_mode, u_sf_blend, u_sf_sort;
uniform vec3  u_sf_rgb;
uniform float u_sf_vol, u_sf_speed, u_sf_amount, u_sf_depth;

uniform int   u_sl_mode, u_sl_blend, u_sl_bwave;
uniform vec3  u_sl_a, u_sl_b;      // already RGB
uniform float u_sl_vol, u_sl_amount, u_sl_size, u_sl_area, u_sl_freq;
uniform float u_sl_center, u_sl_phase, u_sl_jitter, u_sl_bend, u_sl_scroll;

float starfield(vec2 st) {
    if (u_sf_mode == 0) return 0.0;
    float aspect = u_res.x / u_res.y;
    vec2 p = (st - 0.5) * vec2(aspect, 1.0);
    vec2 dir = u_sf_mode == 1 ? vec2(1, 0) : u_sf_mode == 2 ? vec2(0, 1)
             : u_sf_mode == 4 ? vec2(0.707, 0.707) : vec2(0.707, -0.707);
    float density = mix(8.0, 60.0, u_sf_amount);
    float acc = 0.0;
    const int LAYERS = 6;
    for (int k = 0; k < LAYERS; k++) {
        float fk = float(k) / float(LAYERS);
        vec2 q;
        float fade = 1.0;
        if (u_sf_mode == 3) {                       // Z: fly through
            float z = fract(fk - u_time * u_sf_speed * 0.15);
            q = p / (z * (0.5 + u_sf_depth * 2.0) + 0.02);
            fade = smoothstep(1.0, 0.6, z) * smoothstep(0.0, 0.1, z);
        } else {                                    // parallax planes
            float layer_speed = mix(1.0, 0.1, fk * u_sf_depth);
            q = p * (1.0 + fk * u_sf_depth * 3.0) + dir * u_time * u_sf_speed * layer_speed;
        }
        vec2 g = q * density * 0.25;
        vec2 cell = floor(g);
        vec2 f = fract(g) - 0.5;
        float seed = float(k) * 17.0 + 0.0;
        float h = hash21(cell + seed);
        float live = step(1.0 - mix(0.05, 0.6, u_sf_amount), h);
        vec2 o = vec2(hash21(cell + seed + 3.1), hash21(cell + seed + 7.7)) - 0.5;
        float d = length(f - o * 0.7);
        float b = u_sf_sort == 1 ? mix(1.0, 0.15, fk) : hash21(cell + seed + 1.3);
        acc += live * smoothstep(0.12, 0.0, d) * b * fade;
    }
    return clamp(acc, 0.0, 1.0);
}

// Returns (line coverage, B-wave mix) for the scanline generator.
vec2 scanlines(vec2 st) {
    if (u_sl_mode == 0) return vec2(0.0);
    float c, other;
    if (u_sl_mode == 1)      { c = 1.0 - st.y; other = st.x; }
    else if (u_sl_mode == 2) { c = st.x; other = st.y; }
    else if (u_sl_mode == 3) { c = (st.x + 1.0 - st.y) * 0.5; other = st.x - st.y; }
    else                     { c = (st.x + st.y) * 0.5; other = st.x + st.y; }
    if (abs(c - u_sl_center) > u_sl_area * 0.5) return vec2(0.0);
    c += u_sl_bend * (other - 0.5) * (other - 0.5);
    c += u_time * u_sl_scroll * 0.1 + 0.0;
    float idx = floor(c * u_sl_amount);
    c += (hash21(vec2(idx, floor(u_time * 30.0))) - 0.5) * u_sl_jitter / u_sl_amount;
    idx = floor(c * u_sl_amount);
    float f = fract(c * u_sl_amount);
    float on = step(f, u_sl_size / 100.0);
    float bw = wave(u_sl_bwave, idx / u_sl_amount * u_sl_freq + u_sl_phase) * 0.5 + 0.5;
    return vec2(on, bw);
}

void main() {
    vec3 c = texture(u_src, uv).rgb;
    if (u_gen == 0) {
        float s = starfield(uv);
        if (s > 0.0) c = blend(c, u_sf_rgb * s, u_sf_blend, u_sf_vol * (u_sf_blend == 0 ? s : 1.0));
    } else {
        vec2 sl = scanlines(uv);
        if (sl.x > 0.0) c = blend(c, clamp(u_sl_a + u_sl_b * sl.y, 0.0, 1.0), u_sl_blend, u_sl_vol * sl.x);
    }
    fragColor = vec4(c, 1.0);
}
